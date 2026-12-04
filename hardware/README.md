# Hardware files (Vb11)

| Folder | What |
|---|---|
| `stl/` | Every printed part, numbered roughly in build order and already turned for the bed |
| `stl/head_option_A_2.8in/` | The unused 2.8in head, kept for reference |
| `stl/extras/` | Adapter clamp kit, only for a base without adapter screw posts |
| `plates/` | Ready Bambu P2S plates (.3mf) |
| `parts.csv` | One line per STL: part, colour, size, mass, how it sits on the bed |
| `viewer/vb11.html` | Interactive 3D model: download it and open it in a browser (needs internet for the 3D library) |

Print settings and the full table: [docs/printing.md](../docs/printing.md).

STLs keep their positions from the print plates, so they aren't centred at the origin. Slicers re-centre them on import.

There are no editable CAD source files (STEP / Fusion) yet. The parts were generated with scripts (manifold3d CSG). If you need to edit a part, ask in an issue first.
