// the in-game overlay: F2 a performance panel, F1 a settings panel, both off until asked for.
// app::GameInfo::ui calls Draw on the render thread, inside the renderer's own ImGui frame and
// under app::UiLock, so nothing here may block, allocate per frame or trust that a context, a
// window size or a pad exists.
#include "common/overlay.h"

#include "common/cheats.h"
#include "common/input_kbm.h"

#include <algorithm>
#include <atomic>
#include <cfloat>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iterator>

#include <imgui.h>

#include "app/app.h"
#include "core/log.h"
#include "gpu/backend.h"

namespace overlay {

namespace {

// the guest creates its device at 640x480 once and never resizes it, so the host frame target is
// that times the render scale
constexpr float kGuestW = 640.0f, kGuestH = 480.0f;

constexpr int kSamples = 120;  // frame times behind the graph, two seconds at 60 fps

// the frame time ring: written every frame whether or not the panel is up, so the graph is
// already full the moment F2 opens it
struct Ring {
    float ms[kSamples] = {};
    int next = 0;   // where the next sample goes, and the oldest one once the ring is full
    int count = 0;  // samples in the ring, up to kSamples
};
Ring g_ring;

bool g_perf_open = false, g_settings_open = false;
bool g_settings_focus = false;  // the settings window takes focus the frame it opens
float g_ui_scale = 0.0f;        // style and font scale in use, 0 before the first frame
// g_settings_open is the render thread's; this is the copy the window and guest threads read
std::atomic<bool> g_settings_up{false};

constexpr int kDisplayMaximum = 0;

// the settings panel edits a copy and only writes it back on Apply, so a half typed resolution
// never reaches the renderer
struct Draft {
    app::DisplayMode mode = app::DisplayMode::Borderless;
    uint32_t width = 0, height = 0;
    int aspect = 0;
    bool ultrawide = true;
    bool vsync = true;
    uint32_t fps_cap = 60;
    int render_percent = 100;
    uint32_t aniso = 0;
    int hdr = 0;
    int paper_white_nits = 200;
    int peak_nits = kDisplayMaximum;
};
Draft g_draft;
#ifdef _WIN32
constexpr bool kHdrRows = true;
#else
constexpr bool kHdrRows = false;
#endif
bool g_log_rows = false;
char g_rows[512] = "";
app::Mode g_desktop{0, 0};   // read when the panel opens: the mode lookup is a syscall
char g_status[80] = "";      // what the last Apply or Save did
float g_status_left = 0.0f;  // seconds it stays up

constexpr app::Mode kResolutions[] = {
    {1280, 720},  {1280, 800},  {1600, 900},  {1680, 1050}, {1920, 1080}, {1920, 1200},
    {2560, 1080}, {2560, 1440}, {2560, 1600}, {3440, 1440}, {3840, 1080}, {3840, 1600},
    {3840, 2160}, {5120, 1440},
};
constexpr uint32_t kFpsCaps[] = {0, app::kFpsCapRefresh, 30, 60, 72, 120, 144, 165, 240};
constexpr uint32_t kAniso[] = {0, 2, 4, 8, 16};
const char* const kAnisoNames[] = {"As the game asks", "2x", "4x", "8x", "16x"};
const char* const kModeNames[] = {"Fullscreen", "Borderless", "Windowed"};
const char* const kHdrLabels[] = {"Off", "Auto", "On"};
constexpr int kPeakMin = 100, kPeakMax = 2000, kNitStep = 50;

// the dark style this overlay wears, built once at scale 1 and rescaled from it
const ImGuiStyle& BaseStyle() {
    static const ImGuiStyle base = [] {
        ImGuiStyle s;
        ImGui::StyleColorsDark(&s);
        const ImVec4 accent{0.29f, 0.56f, 0.78f, 1.00f};  // muted steel blue, not the ImGui blue
        const ImVec4 accent_hot{0.40f, 0.68f, 0.92f, 1.00f};
        ImVec4* c = s.Colors;
        c[ImGuiCol_Text] = {0.90f, 0.92f, 0.94f, 1.00f};
        c[ImGuiCol_TextDisabled] = {0.48f, 0.52f, 0.58f, 1.00f};
        c[ImGuiCol_WindowBg] = {0.06f, 0.07f, 0.09f, 0.96f};
        c[ImGuiCol_ChildBg] = {0.09f, 0.10f, 0.13f, 0.60f};
        c[ImGuiCol_PopupBg] = {0.08f, 0.09f, 0.11f, 0.98f};
        c[ImGuiCol_Border] = {1.00f, 1.00f, 1.00f, 0.08f};
        c[ImGuiCol_BorderShadow] = {0.00f, 0.00f, 0.00f, 0.00f};
        c[ImGuiCol_FrameBg] = {0.15f, 0.17f, 0.21f, 1.00f};
        c[ImGuiCol_FrameBgHovered] = {0.20f, 0.23f, 0.28f, 1.00f};
        c[ImGuiCol_FrameBgActive] = {0.24f, 0.28f, 0.34f, 1.00f};
        c[ImGuiCol_TitleBg] = {0.06f, 0.07f, 0.09f, 1.00f};
        c[ImGuiCol_TitleBgActive] = {0.10f, 0.12f, 0.15f, 1.00f};
        c[ImGuiCol_TitleBgCollapsed] = {0.06f, 0.07f, 0.09f, 0.80f};
        c[ImGuiCol_ScrollbarBg] = {0.00f, 0.00f, 0.00f, 0.00f};
        c[ImGuiCol_ScrollbarGrab] = {0.24f, 0.28f, 0.34f, 1.00f};
        c[ImGuiCol_ScrollbarGrabHovered] = {0.31f, 0.36f, 0.43f, 1.00f};
        c[ImGuiCol_ScrollbarGrabActive] = accent;
        c[ImGuiCol_CheckMark] = accent_hot;
        c[ImGuiCol_SliderGrab] = accent;
        c[ImGuiCol_SliderGrabActive] = accent_hot;
        c[ImGuiCol_Button] = {0.17f, 0.20f, 0.25f, 1.00f};
        c[ImGuiCol_ButtonHovered] = {0.24f, 0.33f, 0.43f, 1.00f};
        c[ImGuiCol_ButtonActive] = accent;
        c[ImGuiCol_Header] = {0.29f, 0.56f, 0.78f, 0.32f};
        c[ImGuiCol_HeaderHovered] = {0.29f, 0.56f, 0.78f, 0.55f};
        c[ImGuiCol_HeaderActive] = accent;
        c[ImGuiCol_Separator] = {1.00f, 1.00f, 1.00f, 0.10f};
        c[ImGuiCol_SeparatorHovered] = {0.29f, 0.56f, 0.78f, 0.55f};
        c[ImGuiCol_SeparatorActive] = accent;
        c[ImGuiCol_ResizeGrip] = {1.00f, 1.00f, 1.00f, 0.06f};
        c[ImGuiCol_ResizeGripHovered] = {0.29f, 0.56f, 0.78f, 0.55f};
        c[ImGuiCol_ResizeGripActive] = accent;
        c[ImGuiCol_PlotLines] = accent_hot;
        c[ImGuiCol_PlotLinesHovered] = accent_hot;
        c[ImGuiCol_TextSelectedBg] = {0.29f, 0.56f, 0.78f, 0.35f};
        c[ImGuiCol_NavHighlight] = accent;
        s.WindowPadding = {18.0f, 16.0f};
        s.FramePadding = {10.0f, 6.0f};
        s.ItemSpacing = {10.0f, 8.0f};
        s.ItemInnerSpacing = {8.0f, 6.0f};
        s.CellPadding = {8.0f, 5.0f};
        s.IndentSpacing = 18.0f;
        s.ScrollbarSize = 12.0f;
        s.GrabMinSize = 12.0f;
        s.WindowBorderSize = 1.0f;
        s.ChildBorderSize = 1.0f;
        s.PopupBorderSize = 1.0f;
        s.FrameBorderSize = 0.0f;
        s.WindowRounding = 9.0f;
        s.ChildRounding = 7.0f;
        s.FrameRounding = 5.0f;
        s.PopupRounding = 7.0f;
        s.ScrollbarRounding = 9.0f;
        s.GrabRounding = 5.0f;
        s.TabRounding = 6.0f;
        s.WindowTitleAlign = {0.5f, 0.5f};
        s.SeparatorTextBorderSize = 1.0f;
        s.SeparatorTextPadding = {0.0f, 10.0f};
        s.SeparatorTextAlign = {0.0f, 0.5f};
        s.AntiAliasedLines = true;
        s.AntiAliasedFill = true;
        return s;
    }();
    return base;
}

// readable on a 3840x2160 window instead of microscopic: everything grows with the output height,
// in quarter steps so the style is only rebuilt when the window really changes size
void ScaleStyle(ImGuiIO& io) {
    float want = std::clamp(std::round(io.DisplaySize.y / 1080.0f * 4.0f) / 4.0f, 1.0f, 4.0f);
    if (std::fabs(want - g_ui_scale) < 1e-3f) return;
    g_ui_scale = want;
    ImGui::GetStyle() = BaseStyle();
    ImGui::GetStyle().ScaleAllSizes(want);
    io.FontGlobalScale = want;  // ImGui picks the font size up at the next NewFrame
}

void Sample(float dt) {
    // a stall between presents (a load, an alt-tab) would otherwise flatten the graph for seconds
    g_ring.ms[g_ring.next] = std::clamp(dt * 1000.0f, 0.0f, 200.0f);
    g_ring.next = (g_ring.next + 1) % kSamples;
    if (g_ring.count < kSamples) g_ring.count++;
}

// the name of an aspect when it is one of the usual ones, else null
const char* AspectName(float a) {
    struct Named {
        float ratio;
        const char* name;
    };
    static constexpr Named kNamed[] = {
        {4.0f / 3.0f, "4:3"},    {16.0f / 10.0f, "16:10"}, {16.0f / 9.0f, "16:9"},
        {64.0f / 27.0f, "21:9"}, {32.0f / 9.0f, "32:9"},
    };
    for (const Named& n : kNamed)
        if (std::fabs(a - n.ratio) < 0.02f) return n.name;
    return nullptr;
}

// the host frame target for a render scale, exactly as the active backend builds it
void FrameTarget(float scale, uint32_t& w, uint32_t& h) {
    w = uint32_t(std::max<long>(std::lround(kGuestW * scale), 1));
    h = uint32_t(std::max<long>(std::lround(kGuestH * scale), 1));
}

void DrawPerf(double fps) {
    const ImGuiIO& io = ImGui::GetIO();
    const ImGuiStyle& st = ImGui::GetStyle();
    // pinned to the top right corner, out of the way of anything the game puts on screen
    ImGui::SetNextWindowPos({io.DisplaySize.x - st.WindowPadding.x, st.WindowPadding.y}, ImGuiCond_Always,
                            {1.0f, 0.0f});
    ImGui::SetNextWindowSize({270.0f * g_ui_scale, 0.0f}, ImGuiCond_Always);  // height auto fits
    ImGui::SetNextWindowBgAlpha(0.45f);
    constexpr ImGuiWindowFlags kFlags = ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoSavedSettings |
                                        ImGuiWindowFlags_NoFocusOnAppearing | ImGuiWindowFlags_NoMove |
                                        ImGuiWindowFlags_NoNav | ImGuiWindowFlags_NoMouseInputs;
    if (!ImGui::Begin("##simsbo_perf", nullptr, kFlags)) {
        ImGui::End();
        return;
    }

    float last = 0.0f, lo = 0.0f, hi = 0.0f, sum = 0.0f;
    if (g_ring.count > 0) {
        // the ring fills from 0, so entries below count are always the real samples
        lo = hi = g_ring.ms[0];
        for (int i = 0; i < g_ring.count; i++) {
            float v = g_ring.ms[i];
            lo = std::min(lo, v);
            hi = std::max(hi, v);
            sum += v;
        }
        last = g_ring.ms[(g_ring.next + kSamples - 1) % kSamples];
    }

    ImGui::PushStyleColor(ImGuiCol_Text, st.Colors[ImGuiCol_PlotLines]);
    ImGui::Text("%.1f fps", fps);
    ImGui::PopStyleColor();
    ImGui::SameLine(0.0f, st.ItemSpacing.x * 2.0f);
    ImGui::Text("%.2f ms", last);

    char graph[48];
    std::snprintf(graph, sizeof graph, "%.1f - %.1f ms, avg %.1f", lo, hi,
                  g_ring.count ? sum / float(g_ring.count) : 0.0f);
    // values_offset is the oldest sample: the write cursor once the ring has wrapped
    ImGui::PlotLines("##frametime", g_ring.ms, g_ring.count, g_ring.count == kSamples ? g_ring.next : 0, graph,
                     0.0f, hi * 1.25f + 1.0f, {ImGui::GetContentRegionAvail().x, 44.0f * g_ui_scale});

    float scale = app::RenderScale(uint32_t(kGuestH));
    uint32_t rw = 0, rh = 0;
    FrameTarget(scale, rw, rh);
    float aspect = app::TargetAspect();

    const float col = ImGui::CalcTextSize("render ").x;
    char value[48];
    auto row = [col, &value](const char* label) {
        ImGui::TextDisabled("%s", label);
        ImGui::SameLine(col);
        ImGui::TextUnformatted(value);
    };
    std::snprintf(value, sizeof value, "%.0f x %.0f", io.DisplaySize.x, io.DisplaySize.y);
    row("host");
    std::snprintf(value, sizeof value, "%u x %u  (%u%%)", rw, rh, app::Get().render_percent);
    row("render");
    if (const char* name = AspectName(aspect)) std::snprintf(value, sizeof value, "%s  (%.2f)", name, aspect);
    else std::snprintf(value, sizeof value, "%.2f", aspect);
    row("aspect");

    // backend counters (gpu/backend.h): cumulative title-side time, shown in milliseconds
    std::snprintf(value, sizeof value, "%.1f ms", double(gpu::g_perf_capture_ns.load(std::memory_order_relaxed)) / 1e6);
    row("capture");
    std::snprintf(value, sizeof value, "%.1f ms / %llu", double(gpu::g_perf_wait_ns.load(std::memory_order_relaxed)) / 1e6,
                  (unsigned long long)gpu::g_perf_waits.load(std::memory_order_relaxed));
    row("wait");
    std::snprintf(value, sizeof value, "%llu late / %llu block",
                  (unsigned long long)gpu::g_perf_sync_late.load(std::memory_order_relaxed),
                  (unsigned long long)gpu::g_perf_sync_block.load(std::memory_order_relaxed));
    row("sync");

    ImGui::Spacing();
    ImGui::TextDisabled("F1 settings");
    ImGui::End();
}

void SyncDraft() {
    const app::Settings& s = app::Get();
    g_draft.mode = s.display_mode;
    g_draft.width = s.width;
    g_draft.height = s.height;
    g_draft.aspect = int(s.aspect_ratio);
    g_draft.ultrawide = s.ultrawide;
    g_draft.vsync = s.vsync;
    g_draft.fps_cap = s.fps_cap;
    g_draft.render_percent = int(s.render_percent);
    g_draft.aniso = s.aniso;
    g_draft.hdr = int(s.hdr);
    g_draft.paper_white_nits = int(app::PaperWhiteNits());
    g_draft.peak_nits = int(app::PeakNits());
    g_desktop = app::Desktop();
    g_status[0] = '\0';
    g_status_left = 0.0f;
}

void Status(const char* text) {
    std::snprintf(g_status, sizeof g_status, "%s", text);
    g_status_left = 4.0f;
}

void Apply() {
    app::Settings& s = app::Get();
    // The renderer reads the other settings again at every present, so only a change of the window's
    // mode or size needs a new layout.
    bool relayout = s.display_mode != g_draft.mode || s.width != g_draft.width || s.height != g_draft.height;
    s.display_mode = g_draft.mode;
    s.width = g_draft.width;
    s.height = g_draft.height;
    s.aspect_ratio = app::Aspect(g_draft.aspect);
    s.ultrawide = g_draft.ultrawide;
    s.vsync = g_draft.vsync;
    s.fps_cap = g_draft.fps_cap;
    s.render_percent = uint32_t(std::max(g_draft.render_percent, 1));
    s.aniso = g_draft.aniso;
    if (kHdrRows) {
        s.hdr = app::HdrMode(g_draft.hdr);
        s.hdr_paper_white = uint32_t(g_draft.paper_white_nits);
        s.hdr_peak = uint32_t(g_draft.peak_nits);
    }
    if (relayout) app::ApplyDisplay();
}

// the label column of a settings row, with the control stretched across the rest
void Row(const char* label) {
    ImGui::TableNextRow();
    ImGui::TableSetColumnIndex(0);
    ImGui::AlignTextToFramePadding();
    ImGui::TextUnformatted(label);
    ImGui::TableSetColumnIndex(1);
    ImGui::SetNextItemWidth(-FLT_MIN);
    if (g_log_rows) {
        size_t used = std::strlen(g_rows);
        std::snprintf(g_rows + used, sizeof g_rows - used, "%s%s", used ? ", " : "", label);
    }
}

// what a control really does, under it, wrapped to the column
void Note(const char* text) {
    ImGui::PushTextWrapPos(0.0f);
    ImGui::TextDisabled("%s", text);
    ImGui::PopTextWrapPos();
}

bool BeginRows(const char* id, float label_width) {
    if (!ImGui::BeginTable(id, 2, ImGuiTableFlags_SizingFixedFit)) return false;
    ImGui::TableSetupColumn("label", ImGuiTableColumnFlags_WidthFixed, label_width);
    ImGui::TableSetupColumn("control", ImGuiTableColumnFlags_WidthStretch);
    return true;
}

// a frame rate cap, in the words of the row "Frame rate limit" of RecompLauncher
void FpsCapName(uint32_t cap, char (&text)[48]) {
    if (cap == app::kFpsCapRefresh) std::snprintf(text, sizeof text, "Your display's rate");
    else if (cap) std::snprintf(text, sizeof text, "%u fps", cap);
    else std::snprintf(text, sizeof text, "Unlimited");
}

void DrawDisplay() {
    Row("Display mode");
    int mode = int(g_draft.mode);
    if (ImGui::Combo("##mode", &mode, kModeNames, int(std::size(kModeNames)))) g_draft.mode = app::DisplayMode(mode);

    // Borderless always fills the display it is on (main_sdl.cpp's ApplyNow, main.cpp's
    // ApplyNow alike), so a chosen resolution can never size its window: the control is
    // greyed there rather than offered and silently ignored. It stays editable in the
    // two modes that honour it, and the stored value survives a mode switch.
    const bool borderless = g_draft.mode == app::DisplayMode::Borderless;
    Row("Resolution");
    ImGui::BeginDisabled(borderless);
    char text[48];
    if (g_draft.width && g_draft.height) std::snprintf(text, sizeof text, "%u x %u", g_draft.width, g_draft.height);
    else std::snprintf(text, sizeof text, "Desktop (%u x %u)", g_desktop.width, g_desktop.height);
    if (ImGui::BeginCombo("##resolution", text)) {
        std::snprintf(text, sizeof text, "Desktop (%u x %u)", g_desktop.width, g_desktop.height);
        if (ImGui::Selectable(text, !g_draft.width || !g_draft.height)) g_draft.width = g_draft.height = 0;
        for (const app::Mode& m : kResolutions) {
            std::snprintf(text, sizeof text, "%u x %u", m.width, m.height);
            if (ImGui::Selectable(text, g_draft.width == m.width && g_draft.height == m.height)) {
                g_draft.width = m.width;
                g_draft.height = m.height;
            }
        }
        ImGui::EndCombo();
    }
    ImGui::EndDisabled();
    Note(borderless ? "Borderless follows the display, so no resolution applies here. Choose "
                      "Windowed or Fullscreen to set one."
                    : "Windowed sizes the window to this. Fullscreen presents at this size: a real "
                      "display-mode switch where the platform allows one, scaled to the display "
                      "where it does not (Wayland). Desktop is the display's own size.");

    Row("Aspect ratio");
    ImGui::Combo("##aspect", &g_draft.aspect, app::kAspectNames, int(std::size(app::kAspectNames)));
    Note("The shape of the picture. Auto takes the shape of the window or the display. The game draws a 4:3 or a "
         "16:9 picture and chooses when it starts, so a change between those two is complete after a restart.");

    Row("Ultrawide");
    ImGui::Checkbox("##ultrawide", &g_draft.ultrawide);
    const char* ultrawide = app::kGame.hor_plus
                                ? "Shows more of the world on a shape wider than 16:9. This is the SIMSBO_HORPLUS test "
                                  "switch: the HUD stretches with it."
                                : "No effect in this build: the game has no wider view yet, so a shape wider than "
                                  "16:9 gets a 16:9 picture with side bars.";
    Note(ultrawide);
    if (g_log_rows) LOGR("overlay: the Ultrawide row says: %s", ultrawide);

    Row("Vertical sync");
    ImGui::Checkbox("##vsync", &g_draft.vsync);

    Row("Frame rate cap");
    FpsCapName(g_draft.fps_cap, text);
    if (g_log_rows) LOGR("overlay: the Frame rate cap row says: %s", text);
    if (ImGui::BeginCombo("##fpscap", text)) {
        for (uint32_t cap : kFpsCaps) {
            FpsCapName(cap, text);
            if (ImGui::Selectable(text, g_draft.fps_cap == cap)) g_draft.fps_cap = cap;
        }
        ImGui::EndCombo();
    }
    Note("Caps the presented frame rate; the game still steps by the time that really passed.");
}

void DrawHdr() {
    Row("HDR");
    ImGui::Combo("##hdr", &g_draft.hdr, kHdrLabels, int(std::size(kHdrLabels)));
    const app::HdrStatus applied = app::Hdr();
    char status[200];
    if (applied.active && *applied.why) std::snprintf(status, sizeof status, "HDR is on: %s.", applied.why);
    else if (applied.active && applied.display_max_nits)
        std::snprintf(status, sizeof status, "HDR is on: this display peaks at %u nits.", applied.display_max_nits);
    else if (applied.active) std::snprintf(status, sizeof status, "HDR is on: this display does not report its peak.");
    else if (*applied.why) std::snprintf(status, sizeof status, "HDR is off: %s.", applied.why);
    else std::snprintf(status, sizeof status, "HDR is off.");
    ImGui::PushTextWrapPos(0.0f);
    ImGui::TextUnformatted(status);
    ImGui::PopTextWrapPos();
    if (g_log_rows) LOGR("overlay: the HDR row says: %s", status);
    Note("Auto uses HDR while Windows runs the display of the window in HDR. On asks for it on any display. "
         "It needs the Direct3D 12 renderer.");

    ImGui::BeginDisabled(!applied.active);
    Row("Paper white");
    if (ImGui::SliderInt("##paperwhite", &g_draft.paper_white_nits, 80, 480, "%d nits", ImGuiSliderFlags_AlwaysClamp))
        g_draft.paper_white_nits = (g_draft.paper_white_nits + 5) / 10 * 10;
    Note("How bright the game's white is shown in HDR.");

    Row("Peak brightness");
    char text[48];
    if (g_draft.peak_nits != kDisplayMaximum) std::snprintf(text, sizeof text, "%%d nits");
    else if (applied.display_max_nits)
        std::snprintf(text, sizeof text, "Display maximum (%u nits)", applied.display_max_nits);
    else std::snprintf(text, sizeof text, "Display maximum");
    if (ImGui::SliderInt("##peak", &g_draft.peak_nits, kDisplayMaximum, kPeakMax, text,
                         ImGuiSliderFlags_AlwaysClamp)) {
        if (g_draft.peak_nits < kPeakMin)
            g_draft.peak_nits = g_draft.peak_nits < kPeakMin / 2 ? kDisplayMaximum : kPeakMin;
        else g_draft.peak_nits = (g_draft.peak_nits + kNitStep / 2) / kNitStep * kNitStep;
    }
    Note("The brightest the picture gets in HDR. The far left is the display's own maximum.");
    ImGui::EndDisabled();
}

void DrawQuality() {
    Row("Render scale");
    ImGui::SliderInt("##renderscale", &g_draft.render_percent, 50, 200, "%d %%");
    // the same arithmetic the renderer does: the output height, this share of it, over the guest's
    const bool sized = g_draft.mode != app::DisplayMode::Borderless && g_draft.width && g_draft.height;
    app::Mode out = sized ? app::Mode{g_draft.width, g_draft.height} : g_desktop;
    float scale = std::max(out.height * (g_draft.render_percent / 100.0f) / kGuestH, 0.1f);
    uint32_t rw = 0, rh = 0;
    FrameTarget(scale, rw, rh);
    char text[80];
    std::snprintf(text, sizeof text, "%u x %u frame target, from the guest's 640 x 480.", rw, rh);
    Note(text);

    Row("Anisotropic filtering");
    int aniso = 0;
    for (int i = 0; i < int(std::size(kAniso)); i++)
        if (kAniso[i] == g_draft.aniso) aniso = i;
    if (ImGui::Combo("##aniso", &aniso, kAnisoNames, int(std::size(kAnisoNames)))) g_draft.aniso = kAniso[aniso];
    Note("Forced only where the game already filters across mip levels.");
}

void DrawInput() {
    Row("Keyboard and mouse");
    Note(kbm::keyboard_mouse_on ? "On. The Controls page of the launcher turns them off."
                                : "Off while a controller is connected. The Controls page of the launcher turns them on.");
    Row("Move / menus");
    Note("W A S D moves (left stick); arrow keys are the D-pad.");
    Row("Camera");
    Note("Hold the right mouse button and drag, or Q / E to rotate and R / F or the mouse wheel to zoom.");
    Row("Buttons");
    Note("Space A, Escape/Backspace B, X X, Y Y, Z / C triggers, 1 / 2 black / white, Enter Start, "
         "Tab Back, Shift / Ctrl (or middle button) stick clicks.");
}

// The game's own console cheats (common/cheats.h). Each one is entered the way its pad code is, so
// a checkbox is the game's own state of that code and what follows is the game's: the cheat gnome
// appears, and its menu offers the money and motives codes that are on.
struct CheatRow {
    cheats::Code code;
    const char* label;
    const char* note;
};
constexpr CheatRow kCheatRows[] = {
    {cheats::kGnome, "Cheat gnome",
     "R, L, Down, Black, Left, B: the blue gnome appears at the house. The two below are picked "
     "from its menu."},
    {cheats::kMoney, "Give money",
     "L, Black, Right, X, Left: adds Give Money to the gnome, 10,000 Simoleons a pick."},
    {cheats::kMotives, "Fill motives",
     "R, Left, B, Down, White: adds Fill Motives to the gnome."},
    {cheats::kObjects, "Unlock all objects", "Black, Up, Y, Down, R: every buy-mode object available."},
    {cheats::kLocations, "Unlock all locations", "Black, Down, R, L, Down, Y."},
    {cheats::kSocials, "Unlock all socials", "L, R, A, Down, Black."},
    {cheats::kSkins, "Unlock all skins", "L, B, A, Black, Down, Y: the Create-a-Sim items available."},
    {cheats::kTeamPhoto, "Team picture", "R, Black, Down: the development team's picture."},
};

void DrawCheats(bool ingame) {
    // a click only queues the code: the title thread enters it at the top of its next frame
    ImGui::BeginDisabled(!ingame);
    for (const CheatRow& r : kCheatRows) {
        Row(r.label);
        bool on = cheats::On(r.code);
        ImGui::PushID(int(r.code));
        if (ImGui::Checkbox("##cheat", &on)) cheats::Toggle(r.code);
        ImGui::PopID();
        Note(r.note);
    }
    ImGui::EndDisabled();
}


void DrawSettings() {
    const ImGuiIO& io = ImGui::GetIO();
    // centred, auto fitting its height, and resizable once it is up
    ImGui::SetNextWindowPos({io.DisplaySize.x * 0.5f, io.DisplaySize.y * 0.5f}, ImGuiCond_Appearing, {0.5f, 0.5f});
    ImGui::SetNextWindowSize({620.0f * g_ui_scale, 0.0f}, ImGuiCond_Appearing);
    if (g_settings_focus) ImGui::SetNextWindowFocus();
    g_settings_focus = false;
    bool open = true;
    if (!ImGui::Begin("Settings###simsbo_settings", &open,
                      ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoCollapse)) {
        ImGui::End();
        if (!open) g_settings_open = false;
        return;
    }

    const float label_width = ImGui::CalcTextSize("Anisotropic filtering").x + ImGui::GetStyle().ItemSpacing.x;
    const float right = ImGui::GetCursorPosX() + ImGui::GetContentRegionAvail().x;
    ImGui::SeparatorText("Display");
    ImGui::SameLine(right - ImGui::CalcTextSize("Quit game").x - ImGui::GetStyle().FramePadding.x * 2.0f);
    if (ImGui::Button("Quit game")) ImGui::OpenPopup("Quit the game?");
    if (ImGui::BeginPopupModal("Quit the game?", nullptr,
                               ImGuiWindowFlags_AlwaysAutoResize | ImGuiWindowFlags_NoSavedSettings)) {
        ImGui::TextUnformatted("What you did not save is lost.");
        if (ImGui::Button("Keep playing")) ImGui::CloseCurrentPopup();
        ImGui::SameLine();
        if (ImGui::Button("Quit")) app::CloseGame();
        ImGui::EndPopup();
    }
    if (BeginRows("##display_rows", label_width)) {
        DrawDisplay();
        if (kHdrRows) DrawHdr();
        ImGui::EndTable();
    }
    ImGui::SeparatorText("Quality");
    if (BeginRows("##quality_rows", label_width)) {
        DrawQuality();
        ImGui::EndTable();
    }
    ImGui::SeparatorText("Input");
    if (BeginRows("##input_rows", label_width)) {
        DrawInput();
        ImGui::EndTable();
    }
    ImGui::SeparatorText("Cheats");
    const bool ingame = cheats::InGame();
    Note(ingame ? "The game's own pad codes, entered as if typed on the pad. Each click turns one on or off, "
                  "and none is saved."
                : "Codes go in only while the game is running with its cheat latch clear: not before it "
                  "has started, and not in a state that has latched cheats off.");
    if (BeginRows("##cheat_rows", label_width)) {
        DrawCheats(ingame);
        ImGui::EndTable();
    }

    ImGui::Spacing();
    ImGui::Separator();
    ImGui::Spacing();
    const float button = ImGui::GetFontSize() * 6.0f;
    if (ImGui::Button("Apply", {button, 0.0f})) {
        Apply();
        Status("Applied: the renderer takes it from the next frame.");
    }
    ImGui::SameLine();
    if (ImGui::Button("Save", {button, 0.0f})) {
        Apply();
        app::Save();
        Status("Applied and written to settings.toml.");
    }
    ImGui::SameLine();
    if (ImGui::Button("Close", {button, 0.0f})) open = false;

    if (g_status_left > 0.0f) {
        g_status_left -= io.DeltaTime;
        ImGui::TextDisabled("%s", g_status);
    } else {
        ImGui::TextDisabled("F1 closes this panel, F2 shows the frame times.");
    }
    ImGui::End();
    if (!open) g_settings_open = false;
    if (g_log_rows) {
        LOGR("overlay: the settings panel draws the rows %s", g_rows);
        g_log_rows = false;
    }
}

void OpenSettings() {
    g_settings_open = true;
    SyncDraft();
    g_settings_focus = true;
    g_log_rows = true;
    g_rows[0] = '\0';
}

void PanelCommand(const char* command) {
    LOGR("overlay: panel command %s", command);
    if (!std::strcmp(command, "open")) {
        if (!g_settings_open) OpenSettings();
    } else if (!std::strcmp(command, "close")) {
        g_settings_open = false;
    } else if (!std::strncmp(command, "aspect_ratio=", 13)) {
        for (int i = 0; i < int(std::size(app::kAspectNames)); i++)
            if (!std::strcmp(command + 13, app::kAspectNames[i])) g_draft.aspect = i;
    } else if (!std::strncmp(command, "ultrawide=", 10)) {
        g_draft.ultrawide = command[10] == '1';
    } else if (!std::strncmp(command, "display_mode=", 13)) {
        for (int i = 0; i < int(std::size(kModeNames)); i++)
            if (!std::strcmp(command + 13, kModeNames[i])) g_draft.mode = app::DisplayMode(i);
    } else if (!std::strncmp(command, "hdr=", 4)) {
        for (int i = 0; i < int(std::size(app::kHdrNames)); i++)
            if (!std::strcmp(command + 4, app::kHdrNames[i])) g_draft.hdr = i;
    } else if (!std::strncmp(command, "paper_white=", 12)) {
        g_draft.paper_white_nits = std::clamp(std::atoi(command + 12), 80, 480);
    } else if (!std::strncmp(command, "peak=", 5)) {
        const int peak = std::atoi(command + 5);
        g_draft.peak_nits = peak < kPeakMin ? kDisplayMaximum : std::min(peak, kPeakMax);
    } else if (!std::strncmp(command, "resolution=", 11)) {
        unsigned width = 0, height = 0;
        if (std::sscanf(command + 11, "%ux%u", &width, &height) == 2) {
            g_draft.width = width;
            g_draft.height = height;
        }
    } else if (!std::strncmp(command, "fps_cap=", 8)) {
        g_draft.fps_cap = uint32_t(std::atoi(command + 8));
    } else if (!std::strncmp(command, "vsync=", 6)) {
        g_draft.vsync = command[6] == '1';
    } else if (!std::strcmp(command, "apply")) {
        Apply();
    } else if (!std::strcmp(command, "save")) {
        Apply();
        app::Save();
    } else if (!std::strcmp(command, "quit")) {
        app::CloseGame();
    } else {
        LOGE("overlay: unknown panel command %s", command);
    }
}

void ReadPanelCommands() {
    static const char* path = std::getenv("SIMSBO_PANEL");
    if (!path || !path[0]) return;
    static int frames = 0;
    if (++frames % 15) return;
    FILE* f = std::fopen(path, "r");
    if (!f) return;
    static int lines_done = 0;
    char line[64];
    for (int n = 1; std::fgets(line, sizeof line, f); n++) {
        size_t length = std::strlen(line);
        bool line_complete = length && line[length - 1] == '\n';
        if (!line_complete) break;
        if (n <= lines_done) continue;
        lines_done = n;
        line[length - 1] = '\0';
        PanelCommand(line);
    }
    std::fclose(f);
}

}  // namespace

void Draw(double fps) {
    // the renderer calls this inside its frame, but a hook that cannot be reached by a broken
    // context is worth the two compares: this runs on the render thread
    if (!ImGui::GetCurrentContext()) return;
    ImGuiIO& io = ImGui::GetIO();

    // the pad belongs to the game alone: no overlay window can ever act on a button the player
    // pressed, whatever the host's ImGui backend feeds it

    // minimized, or before the backend has a size: nothing to draw into
    if (io.DisplaySize.x < 1.0f || io.DisplaySize.y < 1.0f) return;
    ScaleStyle(io);
    Sample(io.DeltaTime);

    // the host feeds every key to ImGui under the same lock, so these land while the game has
    // focus. F3 is the frame capture's
    if (ImGui::IsKeyPressed(ImGuiKey_F1, false)) {
        if (g_settings_open) g_settings_open = false;
        else OpenSettings();
    }
    ReadPanelCommands();
    if (ImGui::IsKeyPressed(ImGuiKey_F2, false)) g_perf_open = !g_perf_open;
    // the keyboard-to-pad layer stands down while the panel has the keyboard (input_kbm.cpp)
    g_settings_up.store(g_settings_open, std::memory_order_relaxed);

    // the mouse is only ImGui's while the settings panel is up; closed, the overlay captures no
    // click and hides the cursor, and io.WantCaptureMouse stays false
    if (g_settings_open) {
        io.ConfigFlags &= ~ImGuiConfigFlags_NoMouse;
    } else {
        io.ConfigFlags |= ImGuiConfigFlags_NoMouse;
        ImGui::SetMouseCursor(ImGuiMouseCursor_None);
    }

    // the wheel reaches the keyboard-and-mouse pad as a camera zoom pulse (input_kbm.cpp); while
    // the settings panel is up it is the panel's, not the game's
#if !defined(_WIN32)
    // Linux only: on Windows the wheel reaches the pad as WM_MOUSEWHEEL in kbm::Message,
    // and kbm::NoteWheel does not exist there
    if (!g_settings_open && io.MouseWheel != 0.0f) kbm::NoteWheel(int(std::lround(io.MouseWheel)));
#endif

    if (!g_perf_open && !g_settings_open) return;  // closed: the overlay draws nothing else
    if (g_perf_open) DrawPerf(fps);
    if (g_settings_open) DrawSettings();
}

bool SettingsOpen() { return g_settings_up.load(std::memory_order_relaxed); }

}  // namespace overlay
