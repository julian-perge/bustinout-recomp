#include "common/launcher_skin.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <filesystem>
#include <functional>
#include <map>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "core/log.h"

namespace launcher_skin {

namespace {

constexpr const char* kArchive = "textures.arc";
constexpr int kLoadScreens = 8;
constexpr uint32_t kLargestSide = 2048;

using Bytes = std::vector<uint8_t>;

bool Fits(const Bytes& data, size_t at, size_t size) { return at <= data.size() && size <= data.size() - at; }

uint32_t Le32(const Bytes& data, size_t at) {
    return uint32_t(data[at]) | uint32_t(data[at + 1]) << 8 | uint32_t(data[at + 2]) << 16 | uint32_t(data[at + 3]) << 24;
}

uint16_t Le16(const Bytes& data, size_t at) { return uint16_t(data[at] | data[at + 1] << 8); }

bool EndOfName(const Bytes& data, size_t from, size_t& end) {
    auto zero = std::find(data.begin() + ptrdiff_t(std::min(from, data.size())), data.end(), uint8_t(0));
    if (zero == data.end()) return false;
    end = size_t(zero - data.begin());
    return true;
}

struct Entry {
    size_t offset = 0, size = 0;
};

std::map<std::string, Entry, std::less<>> Directory(const Bytes& arc) {
    std::map<std::string, Entry, std::less<>> entries;
    if (!Fits(arc, 0, 4)) return entries;
    size_t at = Le32(arc, 0);
    if (!Fits(arc, at, 4)) return entries;
    const uint32_t count = Le32(arc, at);
    at += 4;
    for (uint32_t i = 0; i < count; i++) {
        size_t end = 0;
        if (!Fits(arc, at, 12) || !EndOfName(arc, at + 12, end)) break;
        Entry entry{Le32(arc, at + 4), Le32(arc, at + 8)};
        if (Fits(arc, entry.offset, entry.size))
            entries.emplace(std::string(arc.begin() + ptrdiff_t(at + 12), arc.begin() + ptrdiff_t(end)), entry);
        at = end + 1 + 8;
    }
    return entries;
}

std::array<uint8_t, 4> Rgb565(uint16_t c) {
    const uint32_t r = c >> 11 & 31, g = c >> 5 & 63, b = c & 31;
    return {uint8_t(r << 3 | r >> 2), uint8_t(g << 2 | g >> 4), uint8_t(b << 3 | b >> 2), 255};
}

void ColourBlock(const uint8_t* block, bool four_colours_always, std::array<std::array<uint8_t, 4>, 16>& texels) {
    const uint16_t c0 = uint16_t(block[0] | block[1] << 8), c1 = uint16_t(block[2] | block[3] << 8);
    std::array<std::array<uint8_t, 4>, 4> palette{Rgb565(c0), Rgb565(c1)};
    for (size_t c = 0; c < 3; c++) {
        if (four_colours_always || c0 > c1) {
            palette[2][c] = uint8_t((2 * palette[0][c] + palette[1][c]) / 3);
            palette[3][c] = uint8_t((palette[0][c] + 2 * palette[1][c]) / 3);
        } else {
            palette[2][c] = uint8_t((palette[0][c] + palette[1][c]) / 2);
            palette[3][c] = 0;
        }
    }
    palette[2][3] = 255;
    palette[3][3] = four_colours_always || c0 > c1 ? 255 : 0;
    const uint32_t picks = uint32_t(block[4]) | uint32_t(block[5]) << 8 | uint32_t(block[6]) << 16 | uint32_t(block[7]) << 24;
    for (size_t i = 0; i < 16; i++) texels[i] = palette[picks >> (2 * i) & 3];
}

bool Blocks(const Bytes& data, size_t at, bool dxt3, app::Picture& out) {
    const size_t block_size = dxt3 ? 16 : 8;
    const size_t across = (out.width + 3) / 4, down = (out.height + 3) / 4;
    if (!Fits(data, at, across * down * block_size)) return false;
    std::array<std::array<uint8_t, 4>, 16> texels;
    for (size_t by = 0; by < down; by++) {
        for (size_t bx = 0; bx < across; bx++) {
            const uint8_t* block = data.data() + at + (by * across + bx) * block_size;
            ColourBlock(block + (dxt3 ? 8 : 0), dxt3, texels);
            for (size_t i = 0; i < 16; i++) {
                const size_t x = bx * 4 + i % 4, y = by * 4 + i / 4;
                if (x >= out.width || y >= out.height) continue;
                if (dxt3) texels[i][3] = uint8_t((block[i / 2] >> (i % 2 * 4) & 15) * 17);
                std::memcpy(out.rgba.data() + (y * out.width + x) * 4, texels[i].data(), 4);
            }
        }
    }
    return true;
}

size_t SwizzledIndex(uint32_t x, uint32_t y, uint32_t width, uint32_t height) {
    size_t index = 0;
    int bit = 0;
    for (uint32_t mask = 1; mask < width || mask < height; mask <<= 1) {
        if (mask < width) index |= size_t((x & mask) != 0) << bit++;
        if (mask < height) index |= size_t((y & mask) != 0) << bit++;
    }
    return index;
}

bool Swizzled32(const Bytes& data, size_t at, app::Picture& out) {
    const size_t count = size_t(out.width) * out.height;
    if (!Fits(data, at, count * 4)) return false;
    for (uint32_t y = 0; y < out.height; y++) {
        for (uint32_t x = 0; x < out.width; x++) {
            const size_t from = SwizzledIndex(x, y, out.width, out.height);
            if (from >= count) return false;
            const uint8_t* bgra = data.data() + at + from * 4;
            uint8_t* rgba = out.rgba.data() + (size_t(y) * out.width + x) * 4;
            rgba[0] = bgra[2];
            rgba[1] = bgra[1];
            rgba[2] = bgra[0];
            rgba[3] = bgra[3];
        }
    }
    return true;
}

void FlipRows(app::Picture& picture) {
    const size_t row = size_t(picture.width) * 4;
    for (uint32_t y = 0; y < picture.height / 2; y++)
        std::swap_ranges(picture.rgba.begin() + ptrdiff_t(y * row), picture.rgba.begin() + ptrdiff_t((y + 1) * row),
                         picture.rgba.begin() + ptrdiff_t((picture.height - 1 - y) * row));
}

bool Texture(const Bytes& arc, const Entry& entry, app::Picture& out) {
    constexpr size_t kNameAt = 20, kHeader = 20;
    constexpr uint8_t kDxt3 = 0x90;
    if (entry.size < kNameAt || std::memcmp(arc.data() + entry.offset, "TXFL", 4) != 0) return false;
    const Bytes file(arc.begin() + ptrdiff_t(entry.offset), arc.begin() + ptrdiff_t(entry.offset + entry.size));
    size_t at = 0;
    if (!EndOfName(file, kNameAt, at)) return false;
    at += 1;
    if (!Fits(file, at, kHeader)) return false;
    const uint8_t format = file[at], bits = file[at + 1];
    out.width = Le16(file, at + 2);
    out.height = Le16(file, at + 4);
    if (!out.width || !out.height || out.width > kLargestSide || out.height > kLargestSide) return false;
    out.rgba.assign(size_t(out.width) * out.height * 4, 0);
    at += kHeader;
    bool decoded = false;
    if (bits == 32) decoded = Swizzled32(file, at, out);
    else if (bits == 4) decoded = Blocks(file, at, false, out);
    else if (bits == 8 && format == kDxt3) decoded = Blocks(file, at, true, out);
    if (decoded) FlipRows(out);
    return decoded;
}

struct Art {
    std::filesystem::path disc;
    std::map<std::string, app::Picture, std::less<>> pictures;
};

const Art& ArtOf(const app::DiscFiles& disc, bool read_again) {
    static Art art;
    static bool loaded = false;
    if (loaded && !read_again && art.disc == disc.Path()) return art;
    static const int load_screen = int(std::time(nullptr) / 86400 % kLoadScreens);
    const std::pair<std::string, std::string> wanted[] = {
        {"logo", "ui_logo256_english_light"},
        {"backdrop", "ui_start_screen"},
        {"hero", "house_load" + std::to_string(load_screen)},
    };
    art = {disc.Path(), {}};
    loaded = true;
    Bytes arc;
    if (!disc.Read(kArchive, arc)) {
        LOGW("launcher skin: the disc has no %s", kArchive);
        return art;
    }
    const auto entries = Directory(arc);
    for (const auto& [name, texture] : wanted) {
        app::Picture picture;
        auto entry = entries.find(texture);
        if (entry != entries.end() && Texture(arc, entry->second, picture)) art.pictures.emplace(name, std::move(picture));
        else LOGW("launcher skin: %s has no picture %s that this build can read", kArchive, texture.c_str());
    }
    return art;
}

struct Colour {
    float r = 0, g = 0, b = 0;
};

Colour Mix(Colour a, Colour b, float t) { return {a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t}; }

float Luminance(Colour c) {
    auto linear = [](float v) { return v <= 0.04045f ? v / 12.92f : std::pow((v + 0.055f) / 1.055f, 2.4f); };
    return 0.2126f * linear(c.r) + 0.7152f * linear(c.g) + 0.0722f * linear(c.b);
}

std::string Hex(Colour c) {
    auto byte = [](float v) { return int(std::lround(std::clamp(v, 0.0f, 1.0f) * 255.0f)); };
    char text[8];
    std::snprintf(text, sizeof text, "#%02x%02x%02x", byte(c.r), byte(c.g), byte(c.b));
    return text;
}

Colour At(const app::Picture& picture, size_t index) {
    const uint8_t* p = picture.rgba.data() + index * 4;
    return {p[0] / 255.0f, p[1] / 255.0f, p[2] / 255.0f};
}

Colour RowsMean(const app::Picture& picture, float from, float to) {
    const uint32_t first = uint32_t(from * float(picture.height)), last = std::max(first + 1, uint32_t(to * float(picture.height)));
    Colour sum;
    size_t count = 0;
    for (uint32_t y = first; y < last && y < picture.height; y++) {
        for (uint32_t x = 0; x < picture.width; x++, count++) {
            const Colour c = At(picture, size_t(y) * picture.width + x);
            sum = {sum.r + c.r, sum.g + c.g, sum.b + c.b};
        }
    }
    if (!count) return sum;
    return {sum.r / float(count), sum.g / float(count), sum.b / float(count)};
}

constexpr int kHueBins = 24;

bool HueBin(Colour c, float least_span, int& bin) {
    const float high = std::max({c.r, c.g, c.b}), low = std::min({c.r, c.g, c.b}), span = high - low;
    if (span <= 0.0f || span < least_span * high) return false;
    float hue = high == c.r ? std::fmod((c.g - c.b) / span, 6.0f) : high == c.g ? (c.b - c.r) / span + 2.0f : (c.r - c.g) / span + 4.0f;
    if (hue < 0) hue += 6.0f;
    bin = int(hue / 6.0f * kHueBins) % kHueBins;
    return true;
}

bool Vivid(const app::Picture& picture, size_t index, int& bin) {
    if (picture.rgba[index * 4 + 3] < 200) return false;
    const Colour c = At(picture, index);
    return std::max({c.r, c.g, c.b}) >= 0.35f && HueBin(c, 0.45f, bin);
}

struct Hues {
    std::array<size_t, kHueBins> count{};
    std::array<float, kHueBins> weight{};
    std::array<Colour, kHueBins> sum{};
};

Hues HuesOf(const app::Picture& picture) {
    Hues hues;
    for (size_t i = 0; i < size_t(picture.width) * picture.height; i++) {
        int bin = 0;
        if (!Vivid(picture, i, bin)) continue;
        const Colour c = At(picture, i);
        const float chroma = std::max({c.r, c.g, c.b}) - std::min({c.r, c.g, c.b}), weight = chroma * chroma;
        Colour& sum = hues.sum[size_t(bin)];
        hues.count[size_t(bin)]++;
        hues.weight[size_t(bin)] += weight;
        sum = {sum.r + c.r * weight, sum.g + c.g * weight, sum.b + c.b * weight};
    }
    return hues;
}

int Distance(int a, int b) {
    const int d = std::abs(a - b);
    return std::min(d, kHueBins - d);
}

bool MainHue(const Hues& hues, int away_from, Colour& out, int& bin) {
    size_t best = 0, all = 0;
    for (int i = 0; i < kHueBins; i++) {
        all += hues.count[size_t(i)];
        if (away_from >= 0 && Distance(i, away_from) < kHueBins / 4) continue;
        if (hues.count[size_t(i)] > best) {
            best = hues.count[size_t(i)];
            bin = i;
        }
    }
    constexpr size_t kLeastShareOfVividPixels = 50;
    if (!best || best * kLeastShareOfVividPixels < all) return false;
    constexpr float kBright = 0.92f;
    const Colour sum = hues.sum[size_t(bin)];
    const float weight = hues.weight[size_t(bin)];
    out = {sum.r / weight, sum.g / weight, sum.b / weight};
    const float high = std::max({out.r, out.g, out.b});
    if (high < kBright) out = {out.r * kBright / high, out.g * kBright / high, out.b * kBright / high};
    return true;
}

void ReplaceAll(std::string& text, std::string_view what, std::string_view with) {
    for (size_t at = text.find(what); at != std::string::npos; at = text.find(what, at + with.size())) text.replace(at, what.size(), with);
}

}  // namespace

bool Picture(const char* name, const app::DiscFiles& disc, app::Picture& out) {
    const Art& art = ArtOf(disc, false);
    auto found = art.pictures.find(std::string_view(name));
    if (found == art.pictures.end()) return false;
    out = found->second;
    return true;
}

bool Style(const app::DiscFiles& disc, std::string& rcss) {
    const Art& art = ArtOf(disc, true);
    auto logo = art.pictures.find("logo"), backdrop = art.pictures.find("backdrop");
    if (logo == art.pictures.end() || backdrop == art.pictures.end() || !art.pictures.contains("hero")) return false;
    const Colour white{1, 1, 1};
    const Colour sky = RowsMean(backdrop->second, 0.0f, 0.1f), ground = RowsMean(backdrop->second, 0.9f, 1.0f);
    const Colour dark = Luminance(sky) < Luminance(ground) ? sky : ground, light = Luminance(sky) < Luminance(ground) ? ground : sky;
    const Hues hues = HuesOf(logo->second);
    Colour first, second;
    int first_bin = -1, second_bin = -1;
    if (!MainHue(hues, -1, first, first_bin)) return false;
    if (!MainHue(hues, first_bin, second, second_bin)) {
        second = Mix(first, white, 0.4f);
        second_bin = -1;
    }
    int backdrop_bin = -1;
    const bool backdrop_has_hue = HueBin(Mix(sky, ground, 0.5f), 0.1f, backdrop_bin);
    if (backdrop_has_hue && second_bin >= 0 && Distance(second_bin, backdrop_bin) > Distance(first_bin, backdrop_bin))
        std::swap(first, second);
    const Colour accent = first, tint = second;
    const std::pair<const char*, Colour> colours[] = {
        {"dark", dark},
        {"ink", Mix(dark, Colour{}, 0.55f)},
        {"panel", Mix(light, white, 0.45f)},
        {"pill", Mix(light, dark, 0.35f)},
        {"pill-deep", Mix(light, dark, 0.6f)},
        {"accent", accent},
        {"accent-light", Mix(accent, white, 0.35f)},
        {"accent-deep", Mix(accent, Colour{}, 0.25f)},
        {"tint", tint},
        {"tint-light", Mix(tint, white, 0.35f)},
    };
    std::string log;
    for (const auto& [name, colour] : colours) {
        ReplaceAll(rcss, "$(" + std::string(name) + ")", Hex(colour));
        log += std::string(log.empty() ? "" : ", ") + name + " " + Hex(colour);
    }
    LOGR("launcher skin: colours from the disc: %s", log.c_str());
    return true;
}

}  // namespace launcher_skin
