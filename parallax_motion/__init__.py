# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Parallax.Rat

bl_info = {
    "name": "Parallax Tools", "author": "Parallax.Rat",
    "version": (1, 7, 0), "blender": (5, 2, 0),
    "location": "3D Viewport > Sidebar > Parallax",
    "description": "Retro texture finishing, rigging, motion export and Godot asset publishing",
    "category": "Animation",
}

import bpy
import json
from bpy.props import FloatProperty, BoolProperty, EnumProperty, IntProperty, PointerProperty, StringProperty
from pathlib import Path
import os
import re
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
PROJECT_HINT = HERE / "project.txt"
ROOT = Path(PROJECT_HINT.read_text(encoding="utf8").strip()) if PROJECT_HINT.exists() else Path.home()
_snapshot = None
_asset_snapshot = None
_asset_job = False
_rig_name = ""
_job = None
_status = "Ready"
_detail = ""
_last = None

ASSET_FOLDERS = (
    ("props", "Prop", "Furniture, equipment and standalone objects"),
    ("environments", "Environment", "Buildings and larger environment meshes"),
    ("products", "Merchandise", "Pickable store products"),
    ("scenery", "Scenery", "Set dressing and decorative geometry"),
    ("forecourt", "Forecourt", "Parking lot and forecourt pieces"),
    ("vehicles", "Vehicle", "Static vehicle models"),
    ("first_person", "First person", "Handheld items and first-person geometry"),
)

# Illustrative character-design heights in metres, not medical growth standards.
HEIGHT_PRESETS = (
    ("MAN_SHORT", "Adult man - short", 1.65),
    ("MAN_AVERAGE", "Adult man - average", 1.78),
    ("MAN_TALL", "Adult man - tall", 1.91),
    ("WOMAN_SHORT", "Adult woman - short", 1.52),
    ("WOMAN_AVERAGE", "Adult woman - average", 1.63),
    ("WOMAN_TALL", "Adult woman - tall", 1.75),
    ("OLDER_MAN", "Elderly man", 1.70),
    ("OLDER_WOMAN", "Elderly woman", 1.57),
    ("TEEN_BOY", "Teen boy (13-17)", 1.67),
    ("TEEN_GIRL", "Teen girl (13-17)", 1.60),
    ("CHILD_OLDER", "Child (9-12)", 1.45),
    ("CHILD_SCHOOL", "Child (6-8)", 1.23),
    ("CHILD_YOUNG", "Child (3-5)", 1.02),
    ("ORIGINAL", "Original default", 1.80),
)


def imperial_height(metres):
    inches = round(metres / 0.0254)
    return f"{inches // 12}' {inches % 12}\""


def height_preset_name(height):
    return next((name for _, name, metres in HEIGHT_PRESETS
                 if abs(height - metres) < 0.00001), "Custom")


class PM_OT_height_preset(bpy.types.Operator):
    bl_idname = "parallax.height_preset"
    bl_label = "Height preset"
    bl_description = "Set the target height only; the selected mesh determines body proportions"
    preset: EnumProperty(items=[
        (key, f"{name} - {metres:.2f} m ({imperial_height(metres)})",
         "Suggested starting height; adjust to suit the character")
        for key, name, metres in HEIGHT_PRESETS
    ])

    def execute(self, context):
        if _job is not None:
            return {"CANCELLED"}
        for key, _, metres in HEIGHT_PRESETS:
            if key == self.preset:
                context.window_manager.parallax_motion.rig_height = metres
                return {"FINISHED"}
        return {"CANCELLED"}


# Intensity, ambient occlusion, skin correction, face contrast, pixel mm,
# palette levels and dithering. Presets change settings, never the source rig.
FINISH_FIELDS = ("strength", "ao", "skin", "contrast", "pixel", "colors", "dither")
FINISH_PRESETS = (
    ("STANDARD", "Standard character", "Balanced enhanced PSX character", (1, .50, .30, .65, 4, 32, .65)),
    ("OLDER", "Older character", "More facial definition and fine texture detail", (1, .65, .40, .85, 3, 32, .70)),
    ("DARK", "Dark clothing", "Preserve shadow detail in dark fabrics", (1, .30, .15, .55, 4, 40, .45)),
    ("MANNEQUIN", "Mannequin", "Subtle contours without skin correction", (1, .35, 0, .15, 4, 32, .50)),
    ("MERCHANDISE", "Merchandise", "Preserve product colours and packaging details", (1, .30, 0, 0, 4, 40, .40)),
    ("ENVIRONMENT", "Environment prop", "Chunkier textures and stronger surface shading", (1, .55, 0, 0, 6, 28, .75)),
    ("ORIGINAL", "Original defaults", "Restore the original Parallax finishing settings", (1, .65, .65, .9, 4, 28, 1)),
)


def finish_preset_name(settings):
    for _, name, _, values in FINISH_PRESETS:
        if all(abs(getattr(settings, "finish_" + field) - value) < 0.00001
               for field, value in zip(FINISH_FIELDS, values)):
            return name
    return "Custom"


class PM_OT_finish_preset(bpy.types.Operator):
    bl_idname = "parallax.finish_preset"
    bl_label = "Texture finishing preset"
    bl_description = "Set all finishing sliders to a starting preset; they remain editable"
    preset: EnumProperty(items=[(key, name, description) for key, name, description, _ in FINISH_PRESETS])

    def execute(self, context):
        if _job is not None:
            return {"CANCELLED"}
        settings = context.window_manager.parallax_motion
        for key, _, _, values in FINISH_PRESETS:
            if key == self.preset:
                for field, value in zip(FINISH_FIELDS, values):
                    setattr(settings, "finish_" + field, value)
                return {"FINISHED"}
        return {"CANCELLED"}


def absolute(path):
    return Path(bpy.path.abspath(path)).expanduser().resolve()


def slug(text):
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", text.strip()).strip("_").lower()


def suggest_name(self, context):
    if self.source:
        self.clip = slug(Path(self.source).stem)


class PM_Settings(bpy.types.PropertyGroup):
    texture_finish: BoolProperty(name="Parallax Texture Finishing", default=True)
    finish_strength: FloatProperty(name="Intensity", default=1, min=.05, max=1.5)
    finish_ao: FloatProperty(name="Ambient occlusion", default=.65, min=0, max=1.5)
    finish_skin: FloatProperty(name="Skin correction", default=.65, min=0, max=1.5)
    finish_contrast: FloatProperty(name="Face contrast", default=.9, min=0, max=1.5)
    finish_pixel: FloatProperty(name="Pixel size (mm)", default=4, min=2, max=10)
    finish_colors: IntProperty(name="Palette levels", default=28, min=4, max=64)
    finish_dither: FloatProperty(name="Dithering", default=1, min=0, max=2)
    asset_name: StringProperty(name="Asset name", description="Leave blank for a single selected mesh's name")
    asset_folder: EnumProperty(name="Category", items=ASSET_FOLDERS, default="props")
    asset_origin: EnumProperty(name="Origin", items=[
        ("WORLD", "Keep world origin", "Preserve positions and alignment, useful for modular environment pieces"),
        ("GROUND", "Ground centre", "Centre the selected group horizontally and put its base at zero")], default="WORLD")
    actor_current: BoolProperty(name="Use current rig", default=True, description="Read the current saved file instead of the saved rig field")
    actor_name: StringProperty(name="Actor name", description="Leave blank to use the export armature name")
    actor_project: StringProperty(name="Project", subtype="DIR_PATH", default=str(ROOT) + os.sep if PROJECT_HINT.exists() else "")
    model_dir: StringProperty(name="Models folder", default="assets/models", description="Project-relative folder for static categories and characters")
    scene_dir: StringProperty(name="Actor scenes", default="entities/people", description="Project-relative folder for editable Node3D scenes")
    motion_dir: StringProperty(name="Animations", default="assets/motion", description="Project-relative folder used by Set up folders")
    strict_rig: BoolProperty(name="Check Parallax skeleton", default=True, description="Check the 65-bone hierarchy for Parallax Motion. Disable to publish other skinned models")
    rig_name: StringProperty(name="Character", default="Character")
    rig_height: FloatProperty(name="Height (m)", default=1.8, min=0.6, max=3.0,
                              description="Total character height in metres; scales the selected model without changing its proportions")
    facing: EnumProperty(name="Faces", items=[("0", "-Y (front view)", ""), ("180", "+Y", ""), ("90", "-X", ""), ("-90", "+X", "")])
    rig_folder: StringProperty(name="Rig folder", subtype="DIR_PATH", default=str(Path.home()) + os.sep)
    mode: EnumProperty(name="Source", items=[
        ("FILE", "Motion file", "Import one animated FBX, GLB, glTF or BVH"),
        ("RIG", "Blender rig", "Bake the evaluated export skeleton in a saved .blend")])
    source: StringProperty(name="Animation", subtype="FILE_PATH", update=suggest_name)
    blend: StringProperty(name="Saved rig", subtype="FILE_PATH", default="")
    armature: StringProperty(name="Export rig", default="Character_Export", description="Skinned armature driven by the controls")
    action: StringProperty(name="Action", description="Exact take name for multi-action files. Leave blank for the active take")
    clip: StringProperty(name="Animation name", default="first_take")
    folder: StringProperty(name="Godot folder", subtype="DIR_PATH", default=str(Path.home()) + os.sep)
    loop: BoolProperty(name="Loop")
    align: BoolProperty(name="Align arm rest pose", default=True, description="Match shoulder to elbow and elbow to wrist directions separately")
    clearance: FloatProperty(name="Arm clearance", default=0, min=-8, max=15, precision=1,
                             description="Extra degrees outward for hanging arms. Fades during gestures")
    travel: BoolProperty(name="Keep horizontal travel", description="Leave off when gameplay moves the actor")
    calibrate: BoolProperty(name="Calibrate from T-pose")
    neutral: IntProperty(name="T-pose frame", default=1)
    mapping: StringProperty(name="Bone map", subtype="FILE_PATH", description="Optional JSON mapping game names to source names")
    advanced: BoolProperty(name="Retargeting options")


def project_paths(p):
    root = absolute(p.actor_project)
    if not p.actor_project or not (root / "project.godot").is_file():
        raise ValueError("Choose the folder containing project.godot")
    def inside(value):
        parts = value.strip().replace(chr(92), "/").strip().rstrip("/").split("/")
        if any(not re.fullmatch(r"[\w -]+", part) or not part.strip() for part in parts):
            raise ValueError("Use relative folders such as art/models without res:// or dot segments")
        path = root.joinpath(*parts)
        if not path.resolve().is_relative_to(root):
            raise ValueError("Output must stay inside the project")
        return path
    return root, inside(p.model_dir), inside(p.scene_dir), inside(p.motion_dir)


def make_folder(root, folder):
    if not folder.resolve().is_relative_to(root):
        raise ValueError("Output must stay inside the project")
    folder.mkdir(parents=True, exist_ok=True)


class PM_OT_setup(bpy.types.Operator):
    bl_idname = "parallax.setup_project"
    bl_label = "Set up folders"
    bl_description = "Create missing folders and set Motion's Godot folder without changing project.godot"

    def execute(self, context):
        p = context.window_manager.parallax_motion
        try:
            root, models, scenes, motion = project_paths(p)
            for folder in [models / key for key, _, _ in ASSET_FOLDERS] + [models / "characters", scenes, motion]:
                make_folder(root, folder)
            p.folder = str(motion) + os.sep
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "Project folders ready")
        return {"FINISHED"}


class PM_PT_project(bpy.types.Panel):
    bl_label = "Parallax Godot Project"
    bl_idname = "PM_PT_project"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Parallax"
    bl_order = 0

    def draw(self, context):
        p = context.window_manager.parallax_motion
        col = self.layout.column()
        col.enabled = _job is None
        for field in ("actor_project", "model_dir", "scene_dir", "motion_dir"):
            col.prop(p, field)
        col.operator("parallax.setup_project", icon="FILE_FOLDER")


def command(p):
    folder = absolute(p.folder)
    if not p.folder or not folder.is_dir():
        raise ValueError("Select an existing Godot output folder")
    name = slug(p.clip)
    if not name or re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]", name):
        raise ValueError("Choose a valid animation name")
    output = folder / (name + ".tres")
    if output.exists():
        raise ValueError(output.name + " exists. Choose another name")
    args = [bpy.app.binary_path, "--factory-startup", "--disable-autoexec", "-b"]
    options = ["--arm-clearance", str(p.clearance)]
    if not p.align:
        options.append("--no-arm-alignment")
    blend = absolute(p.blend)
    if not p.blend or not blend.is_file() or blend.suffix.lower() != ".blend":
        raise ValueError("Choose a saved target rig for the animation")
    if bpy.data.filepath and blend == absolute(bpy.data.filepath) and bpy.data.is_dirty:
        raise ValueError("Save your rig before exporting")
    args.append(str(blend))
    options += ["--rig", p.armature.strip()]
    if p.mode == "FILE":
        source = absolute(p.source)
        if not source.is_file() or source.suffix.lower() not in (".fbx", ".bvh", ".glb", ".gltf"):
            raise ValueError("Select an FBX, BVH, GLB or glTF file")
        options += ["--source", str(source)]
        if p.action.strip():
            options += ["--action", p.action.strip()]
    if p.mapping:
        path = absolute(p.mapping)
        if not path.is_file() or path.suffix.lower() != ".json":
            raise ValueError("Select a JSON bone map or clear the field")
        options += ["--map", str(path)]
    if p.calibrate:
        options += ["--neutral-frame", str(p.neutral)]
    if p.loop:
        options.append("--loop")
    if p.travel:
        options.append("--travel")
    return args + ["--python-exit-code", "1", "-P", str(HERE / "export_motion.py"), "--", str(output)] + options, output


def redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def poll_export():
    global _snapshot, _asset_snapshot
    global _job, _status, _detail, _last
    if not _job:
        return None
    proc, log, target, started = _job
    code = proc.poll()
    if code is None:
        _status = ("Fitting rig... %ds" if _snapshot else "Finishing asset... %ds" if _asset_job else "Exporting... %ds") % (time.monotonic() - started)
        redraw()
        return 0.5
    log.seek(0)
    lines = log.read().decode("utf8", errors="replace").splitlines()
    log.close()
    _job = None
    building = _snapshot is not None
    if building:
        _snapshot.cleanup()
        _snapshot = None
    if _asset_snapshot:
        _asset_snapshot.cleanup()
        _asset_snapshot = None
    print("Parallax Motion:", *lines, sep="\n")
    if code == 0 and target.is_file():
        _last = target
        if building:
            p = bpy.context.window_manager.parallax_motion
            p.blend = str(target)
            p.armature = _rig_name + "_Export"
            p.actor_current = False
            p.actor_name = ""
            p.mode = "RIG"
        _status = "Saved " + target.name
        _detail = next((line for line in lines if line.startswith(("Estimated", "Review weights:"))), "")
        if not _detail:
            _detail = next((line.split(".")[0] for line in lines if line.startswith("Mapped ")), "")
        if _asset_job:
            _detail = next((line for line in lines if line.startswith("Finished ") and "material(s)" in line), "")
    else:
        _last = None
        _status = "Asset failed" if _asset_job else ("Actor failed" if target.suffix in (".tscn", ".png") else ("Rig failed" if building else "Export failed"))
        _detail = next((line for line in reversed(lines) if "Error:" in line and not line.startswith("Error:")), "See Blender system console for details")
    redraw()
    return None


class PM_OT_export(bpy.types.Operator):
    bl_idname = "parallax.export_motion"
    bl_label = "Export to Godot"
    bl_description = "Bake a new Godot Animation resource without modifying the open scene"

    def execute(self, context):
        global _job, _status, _detail, _last, _asset_job
        if _job:
            return {"CANCELLED"}
        try:
            args, target = command(context.window_manager.parallax_motion)
            log = tempfile.TemporaryFile()
            try:
                proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception:
                log.close()
                raise
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _job = (proc, log, target, time.monotonic())
        _asset_job = False
        _status, _detail, _last = "Starting export...", "", None
        bpy.app.timers.register(poll_export, first_interval=0.25, persistent=True)
        return {"FINISHED"}


class PM_OT_current(bpy.types.Operator):
    bl_idname = "parallax.current_rig"
    bl_label = "Use current saved file"

    def execute(self, context):
        if not bpy.data.filepath:
            self.report({"ERROR"}, "Save your rig first")
            return {"CANCELLED"}
        context.window_manager.parallax_motion.blend = bpy.data.filepath
        return {"FINISHED"}


class PM_OT_build_rig(bpy.types.Operator):
    bl_idname = "parallax.build_rig"
    bl_label = "Build Rigify Character"
    bl_description = "Fit a Rigify control rig and Godot skeleton to selected meshes in a new .blend"

    def execute(self, context):
        global _job, _status, _detail, _last, _snapshot, _rig_name, _asset_job
        if _job:
            return {"CANCELLED"}
        p = context.window_manager.parallax_motion
        parts = set(context.selected_objects)
        name = p.rig_name.strip()
        try:
            if context.mode != "OBJECT" or not parts or any(o.type != "MESH" for o in parts):
                raise ValueError("In Object Mode select only the meshes of one character")
            if any(o.find_armature() or o.modifiers or o.data.shape_keys or not o.data.polygons for o in parts):
                raise ValueError("Use unrigged meshes with applied modifiers and no shape keys")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", name):
                raise ValueError("Use 1-40 letters, numbers, underscores or hyphens for the name")
            target = absolute(p.rig_folder) / (name + "_Rigify.blend")
            if not p.rig_folder or not target.parent.is_dir():
                raise ValueError("Choose an existing folder for the new rig")
            if target.exists():
                raise ValueError(target.name + " already exists. Choose a different name")
            _snapshot = tempfile.TemporaryDirectory(prefix="parallax_rig_")
            snapshot = Path(_snapshot.name) / "parts.blend"
            transforms = {o.name: [list(row) for row in o.matrix_world] for o in parts}
            snapshot.with_suffix(".json").write_text(json.dumps(transforms), encoding="utf8")
            bpy.data.libraries.write(str(snapshot), parts, path_remap="ABSOLUTE")
            args = [bpy.app.binary_path, "--factory-startup", "--disable-autoexec", "-b",
                    "--python-exit-code", "1", "-P", str(HERE / "auto_rig.py"), "--",
                    str(snapshot), str(target), name, str(p.rig_height), p.facing]
            log = tempfile.TemporaryFile()
            try:
                proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception:
                log.close()
                raise
        except (OSError, ValueError, RuntimeError) as exc:
            if _snapshot:
                _snapshot.cleanup()
                _snapshot = None
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _rig_name = name
        _job = (proc, log, target, time.monotonic())
        _asset_job = False
        _status, _detail, _last = "Building rig...", "", None
        bpy.app.timers.register(poll_export, first_interval=0.25, persistent=True)
        return {"FINISHED"}


class PM_OT_open_rig(bpy.types.Operator):
    bl_idname = "parallax.open_rig"
    bl_label = "Open rig in new Blender"
    bl_description = "Keep the current work open and launch the generated character separately"

    def execute(self, context):
        if not _last or _last.suffix != ".blend" or not _last.is_file():
            return {"CANCELLED"}
        subprocess.Popen([bpy.app.binary_path, str(_last)])
        return {"FINISHED"}


class PM_PT_rig(bpy.types.Panel):
    bl_label = "Parallax Auto Rig"
    bl_idname = "PM_PT_rig"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Parallax"
    bl_order = 0

    def draw(self, context):
        p = context.window_manager.parallax_motion
        col = self.layout.column()
        col.enabled = _job is None
        col.label(text="Select one full T-pose in Object Mode")
        col.label(text=f"{sum(o.type == 'MESH' for o in context.selected_objects)} meshes selected")
        col.prop(p, "rig_name")
        col.operator_menu_enum("parallax.height_preset", "preset", text="Height: " + height_preset_name(p.rig_height))
        col.prop(p, "rig_height")
        col.label(text="Approx. " + imperial_height(p.rig_height))
        col.prop(p, "facing")
        col.prop(p, "rig_folder")
        row = col.row()
        row.scale_y = 1.4
        row.operator("parallax.build_rig", icon="ARMATURE_DATA")
        if _snapshot or (_last and _last.suffix == ".blend") or _status == "Rig failed":
            import textwrap
            self.layout.label(text=_status)
            for line in textwrap.wrap(_detail, max(22, context.region.width // 8)):
                self.layout.label(text=line)
        if _last and _last.suffix == ".blend":
            col.operator("parallax.open_rig")
            col.operator("wm.path_open", text="Open rig folder").filepath = str(_last.parent)



def actor_input(p):
    if p.actor_current:
        rigs = [o for o in bpy.context.scene.objects if o.type == "ARMATURE" and o.name.endswith("_Export")]
        if len(rigs) != 1 or not bpy.data.filepath:
            raise ValueError("Open a saved Parallax rig or uncheck Use current rig")
        return absolute(bpy.data.filepath), rigs[0].name
    return absolute(p.blend), p.armature.strip()


class PM_OT_actor(bpy.types.Operator):
    bl_idname = "parallax.create_actor"
    bl_label = "Create Godot Actor"
    update_model: BoolProperty(default=False, options={"SKIP_SAVE"})

    def invoke(self, context, event):
        if self.update_model:
            return context.window_manager.invoke_confirm(
                self, event, title="Update Godot Actor?",
                message="Back up and replace the GLB. Keep the scene or create it if missing.",
                confirm_text="Update Actor")
        return self.execute(context)

    preview: BoolProperty(default=False, options={"SKIP_SAVE"})
    bl_description = "Publish the last saved skin and a portable Node3D scene without changing the open file"

    def execute(self, context):
        global _job, _status, _detail, _last, _asset_job
        if _job:
            return {"CANCELLED"}
        p = context.window_manager.parallax_motion
        try:
            source, armature = actor_input(p)
            if not source.is_file() or source.suffix.lower() != ".blend":
                raise ValueError("Choose a saved Rigify .blend file")
            if bpy.data.filepath and source == absolute(bpy.data.filepath) and bpy.data.is_dirty:
                raise ValueError("Save your character edits first, then click Create Godot Actor")
            project, models, scenes, _ = project_paths(p)
            key = slug(p.actor_name.strip() or armature.removesuffix("_Export"))
            if not re.fullmatch("[a-z][a-z0-9_-]{0,47}", key) or re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]", key):
                raise ValueError("Use a name starting with a letter, up to 48 characters")
            target = scenes / (key + ".tscn")
            model = models / "characters" / (key + ".glb")
            if not self.preview and not self.update_model and (target.exists() or model.exists() or Path(str(model)+".import").exists()):
                raise ValueError(key + " already exists. Use Update Godot Actor or a new name")
            args = [bpy.app.binary_path, "--factory-startup", "--disable-autoexec", "-b", str(source),
                    "--python-exit-code", "1", "-P", str(HERE / "export_actor.py"), "--",
                    str(project), armature, key, str(model), str(target), str(int(p.strict_rig))]
            if p.texture_finish:
                args.append(json.dumps({k: getattr(p, "finish_" + k) for k in FINISH_FIELDS}))
            if self.preview:
                if not p.texture_finish:
                    raise ValueError("Enable Texture Finishing to preview")
                target = Path(bpy.app.tempdir) / f"{key}_compare_{time.time_ns()}.png"
                args.append(str(target))
            elif self.update_model:
                args.append("--update")
            log = tempfile.TemporaryFile()
            try:
                proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception:
                log.close()
                raise
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _job = (proc, log, target, time.monotonic())
        _asset_job = False
        _status, _detail, _last = "Creating Actor...", "", None
        bpy.app.timers.register(poll_export, first_interval=0.25, persistent=True)
        return {"FINISHED"}


class PM_PT_actor(bpy.types.Panel):
    bl_label = "Parallax Godot Actor"
    bl_idname = "PM_PT_actor"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Parallax"
    bl_order = 1

    def draw(self, context):
        import textwrap
        p = context.window_manager.parallax_motion
        col = self.layout.column()
        col.enabled = _job is None
        col.prop(p, "actor_current", text="Use current rig")
        if not p.actor_current:
            col.prop(p, "blend")
            col.prop(p, "armature")
        try:
            source, armature = actor_input(p)
        except ValueError:
            col.label(text="Open a rig or uncheck Use current rig")
            return
        if p.actor_current:
            col.label(text=armature, icon="ARMATURE_DATA")
        if bpy.data.filepath and source == absolute(bpy.data.filepath) and bpy.data.is_dirty:
            col.label(text="Save rig edits before exporting", icon="INFO")
        default = armature.removesuffix("_Export")
        col.prop(p, "actor_name", placeholder=default)
        col.prop(p, "actor_project")
        col.prop(p, "strict_rig")
        box = col.box()
        box.prop(p, "texture_finish", text="Use shared texture finishing")
        if p.texture_finish:
            box.label(text="Preset: " + finish_preset_name(p))
            box.operator("parallax.create_actor", text="Preview Actor Before / After", icon="IMAGE_DATA").preview = True
        key = slug(p.actor_name.strip() or default)
        col.label(text=p.scene_dir + "/" + key + ".tscn")
        row = col.row()
        row.scale_y = 1.45
        project = absolute(p.actor_project)
        paths = (p.scene_dir + "/" + key + ".tscn", p.model_dir + "/characters/" + key + ".glb")
        if key and "/" not in key and any((project / path).exists() for path in (*paths, paths[1]+".import")):
            row.operator("parallax.create_actor", text="Update Godot Actor", icon="FILE_REFRESH").update_model = True
            col.label(text="Keeps existing scene and backs up GLB")
        else:
            row.operator("parallax.create_actor", icon="EXPORT").preview = False
        if not _asset_job and ((_job and _job[2].suffix in (".tscn", ".png")) or _status == "Actor failed" or (_last and _last.suffix in (".tscn", ".png"))):
            self.layout.label(text=_status)
            for line in textwrap.wrap(_detail, max(22, context.region.width // 8)):
                self.layout.label(text=line)
            if _last and _last.suffix == ".png":
                self.layout.label(text="Original left / Finished right")
                self.layout.operator("wm.path_open", text="View Comparison").filepath = str(_last)
            if _last and _last.suffix == ".tscn":
                self.layout.label(text="Focus Godot, then drag the scene in")
                self.layout.operator("wm.path_open", text="Open Actors folder").filepath = str(_last.parent)



def static_selection(context):
    parts = set(context.selected_objects)
    if context.mode != "OBJECT" or not parts or any(o.type != "MESH" for o in parts):
        raise ValueError("In Object Mode select only the mesh objects to export")
    if any(o.find_armature() or o.modifiers or o.data.shape_keys or not o.data.polygons for o in parts):
        raise ValueError("Use unrigged meshes with applied modifiers and no shape keys")
    return parts


def static_key(p, parts):
    name = p.asset_name.strip() or (next(iter(parts)).name if len(parts) == 1 else "")
    key = slug(name)
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", key) or re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]", key):
        raise ValueError("Enter an asset name starting with a letter (up to 48 characters)")
    return key


class PM_OT_static_asset(bpy.types.Operator):
    bl_idname = "parallax.static_asset"
    bl_label = "Export static asset"
    bl_description = "Finish and export selected unrigged meshes on a background copy"
    action: EnumProperty(items=[("PREVIEW", "Preview", "Before and after"),
                                ("GODOT", "Godot", "Publish to the selected Godot category"),
                                ("FILE", "File", "Export a standalone GLB")], default="GODOT", options={"SKIP_SAVE"})
    filepath: StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    filter_glob: StringProperty(default="*.glb", options={"HIDDEN"})

    def invoke(self, context, event):
        if self.action != "FILE":
            return self.execute(context)
        try:
            parts = static_selection(context)
            key = static_key(context.window_manager.parallax_motion, parts)
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.filepath = str(Path(bpy.path.abspath("//")) / (key + ".glb")) if bpy.data.filepath else str(Path.home() / (key + ".glb"))
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        global _job, _status, _detail, _last, _asset_snapshot, _asset_job
        if _job:
            return {"CANCELLED"}
        p = context.window_manager.parallax_motion
        try:
            parts = static_selection(context)
            key = static_key(p, parts)
            settings = {k: getattr(p, "finish_" + k) for k in FINISH_FIELDS} if p.texture_finish else None
            if self.action == "PREVIEW":
                if not settings:
                    raise ValueError("Enable Texture Finishing to preview")
                target = Path(bpy.app.tempdir) / f"{key}_static_compare_{time.time_ns()}.png"
            elif self.action == "GODOT":
                project, models, _, _ = project_paths(p)
                folder = models / p.asset_folder
                make_folder(project, folder)
                target = folder / (key + ".glb")
            else:
                if not self.filepath:
                    raise ValueError("Choose a GLB output file")
                target = absolute(self.filepath).with_suffix(".glb")
            if not target.parent.is_dir() or target.exists() or Path(str(target) + ".import").exists():
                raise ValueError("Choose an existing folder and a new model name; existing models are protected")
            _asset_snapshot = tempfile.TemporaryDirectory(prefix="parallax_asset_")
            snapshot = Path(_asset_snapshot.name) / "parts.blend"
            transforms = {o.name: [list(row) for row in o.matrix_world] for o in parts}
            snapshot.with_suffix(".json").write_text(json.dumps(transforms), encoding="utf8")
            bpy.data.libraries.write(str(snapshot), parts, path_remap="ABSOLUTE")
            args = [bpy.app.binary_path, "--factory-startup", "--disable-autoexec", "-b",
                    "--python-exit-code", "1", "-P", str(HERE / "export_static.py"), "--",
                    str(snapshot), str(target), f"px_{p.asset_folder}_{key}", p.asset_origin,
                    "preview" if self.action == "PREVIEW" else "export", json.dumps(settings)]
            log = tempfile.TemporaryFile()
            try:
                proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception:
                log.close()
                raise
        except (OSError, ValueError, RuntimeError) as exc:
            if _asset_snapshot:
                _asset_snapshot.cleanup()
                _asset_snapshot = None
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _job = (proc, log, target, time.monotonic())
        _asset_job = True
        _status, _detail, _last = "Finishing selected meshes...", "", None
        bpy.app.timers.register(poll_export, first_interval=.25, persistent=True)
        return {"FINISHED"}


class PM_PT_texture(bpy.types.Panel):
    bl_label = "Parallax Texture Finishing"
    bl_idname = "PM_PT_texture"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Parallax"
    bl_order = 2

    def draw(self, context):
        import textwrap
        p = context.window_manager.parallax_motion
        col = self.layout.column()
        col.enabled = _job is None
        col.prop(p, "texture_finish", text="Enable finishing")
        if p.texture_finish:
            col.operator_menu_enum("parallax.finish_preset", "preset", text="Preset: " + finish_preset_name(p))
            for field in FINISH_FIELDS:
                col.prop(p, "finish_" + field, slider=True)
        col.label(text="Shared with Godot Actor")
        box = col.box()
        box.label(text="Selected static meshes", icon="MESH_DATA")
        box.label(text="Skin and face settings are actor-only")
        box.prop(p, "asset_name")
        box.prop(p, "asset_origin")
        if p.texture_finish:
            box.operator("parallax.static_asset", text="Preview Before / After", icon="IMAGE_DATA").action = "PREVIEW"
        box.operator("parallax.static_asset", text="Export GLB...", icon="EXPORT").action = "FILE"
        box.separator()
        box.prop(p, "actor_project", text="Godot project")
        box.prop(p, "asset_folder")
        box.label(text=p.model_dir + "/" + p.asset_folder + "/")
        box.operator("parallax.static_asset", text="Import into Godot", icon="EXPORT").action = "GODOT"
        if _asset_job:
            self.layout.label(text=_status)
            for line in textwrap.wrap(_detail, max(22, context.region.width // 8)):
                self.layout.label(text=line)
            if _last and _last.suffix == ".png":
                self.layout.label(text="Original left / Finished right")
                self.layout.operator("wm.path_open", text="View Comparison").filepath = str(_last)
            elif _last and _last.suffix == ".glb":
                self.layout.operator("wm.path_open", text="Open output folder").filepath = str(_last.parent)


class PM_PT_motion(bpy.types.Panel):
    bl_label = "Parallax Motion"
    bl_order = 3
    bl_idname = "PM_PT_motion"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Parallax"

    def draw(self, context):
        import textwrap
        layout = self.layout
        p = context.window_manager.parallax_motion
        col = layout.column()
        col.enabled = _job is None
        col.prop(p, "mode", expand=True)
        box = col.box()
        box.prop(p, "blend", text="Target rig")
        box.operator("parallax.current_rig")
        box.prop(p, "armature")
        if p.mode == "FILE":
            box.label(text="FBX  /  BVH  /  GLB  /  glTF")
            box.prop(p, "source", text="")
            box.prop(p, "action", placeholder="Active take")
        else:
            box.label(text="Uses saved timeline range")
        col.prop(p, "clip")
        col.prop(p, "folder")
        col.prop(p, "loop")
        col.prop(p, "travel")
        if p.mode == "FILE":
            col.prop(p, "align")
        col.prop(p, "clearance", text="Arm clearance (deg)", slider=True)
        col.prop(p, "advanced", icon="TRIA_DOWN" if p.advanced else "TRIA_RIGHT", emboss=False)
        if p.advanced:
            opts = col.box()
            opts.prop(p, "mapping")
            opts.prop(p, "calibrate")
            if p.calibrate:
                opts.prop(p, "neutral")
        col.label(text=slug(p.clip) + ".tres")
        row = col.row()
        row.scale_y = 1.5
        row.operator("parallax.export_motion", icon="EXPORT")
        if _asset_job or (_last and _last.suffix in (".tscn", ".png")) or _status == "Actor failed":
            return
        layout.label(text=_status)
        for line in textwrap.wrap(_detail, max(22, context.region.width // 8)):
            layout.label(text=line)
        if _last:
            layout.operator("wm.path_open", text="Open output folder", icon="FILE_FOLDER").filepath = str(_last.parent)
        layout.label(text="Load the animation in Godot")


classes = (PM_Settings, PM_OT_setup, PM_PT_project, PM_OT_height_preset, PM_OT_finish_preset, PM_OT_export, PM_OT_current, PM_OT_build_rig, PM_OT_open_rig, PM_OT_actor, PM_OT_static_asset, PM_PT_rig, PM_PT_actor, PM_PT_texture, PM_PT_motion)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.parallax_motion = PointerProperty(type=PM_Settings)


def unregister():
    global _job
    if bpy.app.timers.is_registered(poll_export):
        bpy.app.timers.unregister(poll_export)
    if _job:
        _job[1].close()
        _job = None
    del bpy.types.WindowManager.parallax_motion
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

