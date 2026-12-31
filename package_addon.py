# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Parallax.Rat

from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
parser = ArgumentParser(description="Package the Parallax Tools Blender add-on.")
parser.add_argument("--project", type=Path, help="Optional local Godot project folder (not committed).")
args = parser.parse_args()
folder = root / "parallax_motion"
output = root / "dist" / "ParallaxTools.zip"
output.parent.mkdir(exist_ok=True)
files = ("__init__.py", "auto_rig.py", "export_actor.py", "export_motion.py", "export_static.py", "retro_palette.py", "static_texture_finish.py", "texture_finish.py")
with ZipFile(output, "w", ZIP_DEFLATED) as archive:
    archive.write(root / "LICENSE", "parallax_motion/LICENSE")
    for name in files:
        archive.write(folder / name, "parallax_motion/" + name)
    if args.project:
        project = args.project.resolve()
        if not (project / "project.godot").is_file():
            raise ValueError("Choose a folder containing project.godot")
        archive.writestr("parallax_motion/project.txt", str(project))
print(output)
