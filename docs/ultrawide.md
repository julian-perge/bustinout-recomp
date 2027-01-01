# A view wider than 16:9

The port does not have it. A window wider than 16:9 shows the 16:9 picture with black bars, and the
setting `ultrawide` changes nothing. This page says what is there for such a view, what is missing, and
why two attempts were taken back. [picture-rect.md](picture-rect.md) explains the words of this page.

## What is there

The test switch `SIMSBO_HORPLUS=1` turns on the parts that exist. It is no setting for players: in a test
on 2026-12-04 it filled a window of 1680x720, and the HUD was stretched with the picture.

- **The frame.** The SDK makes the frame wider, with the 640 columns of the console in its middle
  (`pad` in `sdk/runtime/gpu/target.h`). `HostAspect` in `sdk/runtime/app/settings.cpp` returns 0 without
  `GameInfo::hor_plus`, and then nothing here acts.
- **The scale of the 3D programs.** The SDK multiplies the vertex constant that
  `GameInfo::hor_plus_scale` names (`DrawVertexConstants` in `sdk/runtime/gpu/backend_common.cpp`). This game names 97.
- **The projection.** The hook of `sub_001287C0` in `src/game/hooks.cpp` returns the wide aspect to the
  callers in its list `kProjectionReturns`. `SIMSBO_NO_WIDE=1` turns this hook off.

## What is missing

The list `kProjectionReturns` is not right. Each caller below was compared with the recompiled code on
2027-01-01: it calls slot `+0x90` of the object at `[0x35D438]`, which is `sub_001287C0`. What a caller is for
comes from an analysis of 2026-10-19, and no run has shown it.

| Return addresses | What they are | What to do |
| --- | --- | --- |
| `0x8E508`, `0x8E577`, `0x8E761` | The camera of the household | Add them. Without them the world of the household keeps 16:9 and is stretched |
| `0x8DE62`, `0x8DF88`, `0x7812C`, `0xCF73C`, `0xE761E`, `0xD2201` | Other cameras, `0x8DF88` for the split screen and `0xE761E` for the neighbourhood | Add them |
| `0x1E424`, `0x1E44B`, `0x1E5A4`, `0x1E5CB` | Calls on another object, with an argument on the stack. They never reach the hook | Take them out of the list |
| `0xA4EA8`, `0xD1678`, `0xAF18C`, `0xAF4F7` | Small 3D previews in menus, and the place of HUD objects | Never add them: they must keep 16:9 |

`DrawVertexConstants` scales each 3D draw into the frame, also a small 3D view inside the HUD. Such a view must
keep its scale and only move with the HUD.

## How to know that it works

Look at a loaded household, because the menus show neither fault. There are no bars. The HUD has the size
that it has with `ultrawide = false`. There is more world at the sides, and each object has the same height
as before.

## Two attempts that were taken back

> **History.** Both are from October 2026, on the SDK that the port used first.

- The first moved each draw to the middle of a wider frame, and the renderer did not make the frame wider.
  Everything stood 110 pixels too far to the right.
- The second changed only the projection (`4202a7a`, taken back in `b3b1762`). The HUD stood left of the
  middle, and the picture was squeezed into 4:3.

So the frame, the projection, the place of the HUD and the shape of the shown picture must change in one
commit, and a loaded household must prove it first.
