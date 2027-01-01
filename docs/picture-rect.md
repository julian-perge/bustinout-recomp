# The picture of the game

How the game sizes its picture, its 2D elements and its 3D view. Read this before you change
`src/common/game_info.cpp`, a hook on the picture, or the renderer. [ultrawide.md](ultrawide.md) is about a
view wider than 16:9. The addresses are those of `default.xbe`. They were compared with the instructions
in the recompiled code on 2027-01-01.

## The picture is smaller than the frame

`sub_001293C0` chooses a video mode. It asks Direct3D for a frame, and keeps a second, smaller size for
the picture in it:

| Mode (`+0x270`) | Frame | Picture | The picture starts at |
| --- | --- | --- | --- |
| 0, standard | 640x480 (`0x1294AE`, `0x12953E`) | 640x448 (`0x1294BE`, `0x129548`) | (0, 16) |
| 1, 480p | 720x480 | 680x448 | (20, 16) |
| 2, 720p | 1280x720 | 1200x660 | (40, 30) |

A television hid the 32 lines without a picture. `picture_top = 16` and `picture_height = 448` in
`src/common/game_info.cpp` cut them off. Both numbers are for mode 0. Mode 2 needs the 720p flag of the
console, which the SDK never sets (`VideoFlags` in `sdk/runtime/kernel/xboxkrnl.cpp`).

## 2D elements

The menus, the HUD, the text and the keyboard for the name are drawn in a space of 640 by 448. The game
multiplies with 1/640 at `0x2E88D4` and 1/448 at `0x2E88D8`, for example at `0xCAEEA` and `0xCAF02`. The
vertex constants c121 to c124 then place the result in the frame. They do not use the aspect of the
picture, so a wider 3D view does not move a 2D element by itself.

## Positions count double

In the modes 0 and 1 the game asks for a frame with four samples in each pixel (`MultiSampleType` 0x2222,
`sub_00128BD0`), and its vertex programs give positions in those samples: twice the pixels in each
direction (`0x128C07`). The SDK keeps the frame at its asked size and divides the positions by the same 2
(`SetMultiSampleType` in `sdk/runtime/xdk/d3d8.cpp`). A renderer that leaves this out shows the top left
quarter of the picture at twice its size.

The intro movie takes the same path as a 2D element. It is one rectangle with a texture of 640x448, drawn
at `0x173407`.

## 4:3 and 16:9

The game has one switch for a wide picture, and the setting of the console decides it:

1. `sub_0022AC85` asks the kernel for the video flags (`ExQueryNonVolatileSetting`, index 8). The SDK
   answers "wide" for each `aspect_ratio` but `4:3`, and for `auto` when the output is 3:2 or wider
   (`Widescreen` in `sdk/runtime/app/settings.cpp`).
2. `sub_001293C0` keeps the answer at `+0x274` (`0x12945B`). It does so once, so a change of the setting is
   complete after a restart.
3. `sub_001287C0` returns 16:9 when the byte is set, and the width of the frame divided by its height when
   it is not.
4. `sub_00130BC0` divides the horizontal part of the projection by that aspect (`0x130C5D`). The vertical
   part stays the same, so 16:9 shows more of the world at the sides.

The frame has 640x480 pixels in both shapes. The SDK stretches it to 16:9 when it shows it, as a television
did, so the HUD is wider in 16:9 than in 4:3.
