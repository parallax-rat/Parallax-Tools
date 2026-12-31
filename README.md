# Parallax Tools

**Blender 5.2 · Godot 4 · Version 1.7.0 · GPL-3.0-or-later**

[Download the Blender installer](https://github.com/parallax-rat/Parallax-Tools/releases/download/v1.7.0/ParallaxTools-v1.7.0.zip)

Prepare retro textures, export props, rig characters and bake animations from Blender’s **Parallax** sidebar. Publish directly to an existing Godot project or save a standalone GLB. Direct publishing uses Godot’s built-in GLB importer. No Godot add-on, custom shader, base scene or autoload is required.

[Install](#install) · [Configure Godot](#configure-godot) · [Textures](#texture-finishing) · [Static assets](#static-assets) · [Auto Rig](#auto-rig) · [Actors](#godot-actor) · [Motion](#motion-export) · [Troubleshooting](#troubleshooting)

```mermaid
flowchart LR
    A[Selected meshes] --> B[Texture Finishing]
    B --> C[Standalone GLB]
    B --> D[Godot model folder]
    E[T-pose] --> F[Auto Rig]
    F --> G[Saved Blender rig]
    G --> H[Godot Actor]
    H --> I[Skinned GLB + Node3D scene]
    G --> J[Motion]
    K[Animation file] --> J
    J --> L[Godot Animation resource]
```

## Install

1. Download the **installable add-on ZIP** from the [releases page](https://github.com/parallax-rat/Parallax-Tools/releases) for the version you want. To build this version from source, run `python package_addon.py` in the repository root and use `dist/ParallaxTools.zip`.
2. In Blender, open **Edit → Preferences → Add-ons → menu → Install from Disk**. Select the intact add-on ZIP and enable **Parallax Tools**.
3. Hover over the 3D Viewport, press **N**, then open **Parallax**. The internal module name is `parallax_motion`. Disable older copies if two versions appear.

> **Upgrading to 1.7** · Auto Rig generates a fresh export skeleton from a fitted Rigify rig. Save your previous rigs and clips. Re-export clips against each target rig and check shoulders, feet and attachments. No character files or skeletons are bundled.

## Configure Godot

Open an existing Godot 4 project or create an empty one and save it. In Blender, expand **Parallax Godot Project**. Choose the directory that contains `project.godot` in **Project**. For example, if the file is `D:/Games/Example/project.godot`, select `D:/Games/Example/`.

| Field | Default | Example custom value | Purpose |
| --- | --- | --- | --- |
| Project | Empty in the release | `D:/Games/Example/` | Shared by static assets and actors |
| Models folder | `assets/models` | `Art/Models` | Parent of the seven static categories and `characters` |
| Actor scenes | `entities/people` | `Scenes/Characters` | Editable actor scenes |
| Animations | `assets/motion` | `Art/Clips` | Destination copied to Motion’s Godot folder during setup |

Enter the last three fields **relative to the project root**. Use letters, numbers, spaces, underscores, hyphens and directory separators. Omit drive letters, leading slashes, `res://` and dot segments.

Click **Set up folders**. This creates missing directories and sets Motion’s output folder. It leaves existing files and `project.godot` alone. You can run it again safely. **Repeat setup after changing projects or folder names**, since Motion’s Godot folder is an independent path after setup. Check paths when reopening Blender. These are session settings.

With the example values, publishing produces this layout.

```text
Example/
├── project.godot
├── Art/
│   ├── Models/
│   │   ├── props/test_box.glb
│   │   └── characters/clerk.glb
│   └── Clips/walk.tres
└── Scenes/Characters/clerk.tscn
```

### Check the connection with a cube

Select only the default cube in Object Mode. In **Parallax Texture Finishing**, turn off **Enable finishing**, set **Asset name** to `test_box`, select **Prop** and click **Import into Godot**. Wait for the job to finish. Switch to Godot, let the FileSystem refresh, then drag `test_box.glb` into a 3D scene. If you kept the defaults, look in `res://assets/models/props/`.

For standalone exports, skip project setup and use **Export GLB...**. For a textured example, turn finishing back on.

### Make your first textured export

**1. Prepare a copy.** Start with a UV-mapped model such as a textured carton. In Object Mode select only its mesh. Apply any modifiers on the copy. Use a mesh with faces, active UVs and an Image Texture connected directly to the Principled BSDF Base Color input.

**2. Set the look.** Open Parallax Texture Finishing. Turn on **Enable finishing**, select **Merchandise**, type `carton_test` in Asset name and select **Ground centre**.

**3. Compare.** Choose **Preview Before / After**. Wait for the background job, then open **View Comparison**. Check lettering on the right against the original on the left.

**4. Save.** Choose **Export GLB...** and a new filename in an existing folder. Use **Open output folder** after completion. Import the GLB into an empty scene and check its size and base position.

> Only one job runs at a time. A disabled panel can mean another panel is busy. Comparisons are temporary PNGs. Copy any you want to keep before closing Blender.

## Texture Finishing

Use the same finishing controls for static assets and actors. Changes in this panel also affect the next actor preview or export.

**Enable finishing** starts on. Turning it off hides the preset and sliders, disables comparison previews and bypasses the finishing pass during export. The actor panel calls this same switch **Use shared texture finishing**.

| Control | Range | Default | What changes |
| --- | --- | --- | --- |
| Intensity | 0.05–1.50 | 1.00 | Scales shading, wear and dithering. Below 1, more of the sampled source color shows through. Above 1, the color blend is already at full strength. |
| Ambient occlusion | 0–1.50 | 0.65 | Darkens recesses and contact areas in the texture. Reduce this if folds look sooty. Zero removes the AO contribution. |
| Skin correction | 0–1.50 | 0.65 | Actors only. Cools and desaturates warm skin-like colors. Check brown hair and tan cloth too, since the test uses color. |
| Face contrast | 0–1.50 | 0.90 | Actors only. Adds tonal separation and directional shading, strongest high on the body. Lower it for harsh brows or cheeks. |
| Pixel size (mm) | 2–10 | 4 | Sets the approximate surface width of a texture pixel. A larger value gives chunkier edges. Check model scale first. |
| Palette levels | 4–64 | 28 | Sets the target number of representative colors per processed image. Raise it to keep similar shades distinct. |
| Dithering | 0–2 | 1.00 | Mixes nearby palette colors into a fine pattern. Raise it to break up bands. Reduce it for clean labels. Zero still leaves the separate wear effect. |

### Read the preview

Inspect the same feature on both sides. If lettering disappears, lower Pixel size first. If two colors merge, raise Palette levels. If a shadow becomes a black patch, lower Ambient occlusion. Change one control and preview again.

> Finishing changes texture appearance. Mesh density, collision and gameplay behavior stay separate. Lighting in the final Godot scene can change how the result reads.

## Choose a finishing preset

Each preset loads all seven sliders. A manual combination that doesn’t match a preset displays Custom. Select Original defaults to reset the values.

| Preset | Intensity | AO | Skin | Face | mm | Levels | Dither |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Standard character | 1 | 0.5 | 0.3 | 0.65 | 4 | 32 | 0.65 |
| Older character | 1 | 0.65 | 0.4 | 0.85 | 3 | 32 | 0.7 |
| Dark clothing | 1 | 0.3 | 0.15 | 0.55 | 4 | 40 | 0.45 |
| Mannequin | 1 | 0.35 | 0 | 0.15 | 4 | 32 | 0.5 |
| Merchandise | 1 | 0.3 | 0 | 0 | 4 | 40 | 0.4 |
| Environment prop | 1 | 0.55 | 0 | 0 | 6 | 28 | 0.75 |
| Original defaults | 1 | 0.65 | 0.65 | 0.9 | 4 | 28 | 1 |

AO = Ambient occlusion. Skin = Skin correction. Face = Face contrast. Static assets ignore Skin and Face.

### Match the look to the subject

**Standard character** gives a balanced starting point for faces and fabric. Choose **Older character** when fine creases need to survive the smaller texture pixels.

**Dark clothing** keeps more shades and uses less occlusion to retain folds. **Mannequin** avoids skin correction and uses light facial shading for painted plastic.

**Merchandise** helps preserve graphics on packaging. **Environment prop** uses larger pixels and more occlusion for fixtures, furniture or weathered metal.

**Original defaults** restores the startup values, including stronger skin correction and dithering than Standard character.

> Preset and Category work independently. For example, use Merchandise to keep a punch clock’s dial readable, then choose Prop as its Godot destination.

## Static assets

Select one or more unrigged mesh objects in Object Mode. Each needs faces, applied modifiers and no shape keys. Exclude cameras, lights and helpers.

```text
Keep world origin                 Ground centre
                  ┌────┐               ┌────┐
                  │mesh│               │mesh│
                  └────┘               │    │
───────+──────────────────        ─────└──+─┘─────
       world zero                      group base
```

**Keep world origin** preserves offsets for modular pieces. **Ground centre** centers the whole selection horizontally and places its lowest bounding-box point at zero.

**Asset name** can be blank for a single mesh, which uses its object name. For multiple meshes, enter one group name. Use 1–48 characters starting with a letter. Spaces become underscores and names convert to lowercase. Avoid reserved names such as CON or AUX.

**Preview Before / After** compares the selection. **Export GLB...** opens a file chooser for standalone use. **Import into Godot** writes a GLB to the selected project and category. Both export routes protect existing GLBs and matching .glb.import files.

### Choose a Category

| Category | Subfolder under Models folder | Typical use |
| --- | --- | --- |
| Prop | props/ | Furniture, equipment and standalone objects |
| Environment | environments/ | Buildings and larger environment meshes |
| Merchandise | products/ | Pickable store products |
| Scenery | scenery/ | Set dressing and decorative geometry |
| Forecourt | forecourt/ | Parking lot and forecourt pieces |
| Vehicle | vehicles/ | Static vehicle models |
| First person | first_person/ | Handheld items and first-person geometry |

**Godot project** mirrors the Project field. The category controls the subfolder. Exporting a GLB adds the model to the project. Instance it in your scene and add any collision or gameplay behavior you need. For an existing prop, keep the original parent node and replace its visual child.

## Auto Rig

Build a new character file from one upright T-pose. The selected geometry defines body proportions and the height setting scales the whole character.

### Prepare the character

Enable Rigify and install its Rigodotify five-finger feature set. Auto Rig fits that local metarig to the selected character, generates Rigify controls and creates a separate 65-bone export armature from the deform bones. No reference GLB is needed.

### How automatic weights work

Each mesh is bound to the export armature with Blender’s automatic bone heat weights. For vertices with no weights, the tool blends up to four nearby bone segments. Each vertex keeps up to four normalized influences. If the panel reports fallback weights, inspect those parts in Weight Paint. A fully weighted mesh can still bend poorly, especially with loose clothing, overlapping geometry or small fingers.

```mermaid
flowchart LR
    A[Aligned T-pose meshes] --> B[Fitted Rigify metarig]
    B --> C[Rigify controls]
    C --> D[65 export bones]
    D --> E[Automatic weights]
    E --> F[Pose and inspect]
```

In Object Mode select the body, clothing and other intended mesh parts together. Check the mesh count in **Parallax Auto Rig**. Exclude scenery, armatures and empty objects. Apply modifiers on a working copy and remove shape keys. Keep arms straight out to the sides.

| Field | How to set it |
| --- | --- |
| Character | Defaults to Character. Use 1–40 letters, digits, underscores or hyphens. For example, Clerk produces Clerk_Rigify.blend. |
| Height / Height (m) | Choose a preset or enter 0.60–3.00 m. The default is 1.80 m. The feet-and-inches readout rounds to the nearest inch. |
| Faces | Choose the direction the character is looking in Blender. Use −Y for front view by default, or +Y, −X or +X to match the model. |
| Rig folder | Choose an existing output directory outside the Godot project to avoid importing the .blend itself. The release starts in your home folder. Pick another name if the target file already exists. |


Click **Build Rigify Character**. A background Blender process fits the rig from a copy of the selection. After success, choose **Open rig in new Blender** or **Open rig folder**.

## Height and fit checks

Presets change height only. Pick the closest starting point, then enter a precise measurement for your character. These are artistic starting values.

| Height preset | Meters | Height preset | Meters |
| --- | --- | --- | --- |
| Adult man - short | 1.65 | Elderly woman | 1.57 |
| Adult man - average | 1.78 | Teen boy (13-17) | 1.67 |
| Adult man - tall | 1.91 | Teen girl (13-17) | 1.60 |
| Adult woman - short | 1.52 | Child (9-12) | 1.45 |
| Adult woman - average | 1.63 | Child (6-8) | 1.23 |
| Adult woman - tall | 1.75 | Child (3-5) | 1.02 |
| Elderly man | 1.70 | Original default | 1.80 |

**Exact height example.** For a 1.20 m character, choose Child (6-8) and change 1.23 to 1.20. The label reads Custom. A fixed display mannequin can also go straight through the static workflow at its modeled size.

### Test before publishing

**Pose the controls.** In the generated file select `Clerk_Controls` for a character named Clerk. In Pose Mode bend an elbow, lift one knee and turn the head. Follow the shoulders, cuffs, knees and hair as you move.

**Check the export skeleton.** The skinned armature is `Clerk_Export`. It should follow the controls. Inspect fingers and seams closely on stylized figures. Correct any poor automatic weights before exporting.

**Save the file.** Clear test poses you don’t intend to keep. Save changes before using Godot Actor or exporting the Blender rig timeline.

> For a rejected pose, check the selected group after facing correction. Width must be greater than 72% and less than 134% of height. Depth must be at most half the height. Stray accessories can distort these measurements.

## Godot Actor

Publish a saved character without embedding its animations. The exporter uses the skinned meshes attached to the chosen armature and writes a separate scene you can edit in Godot.

1. Save your Blender file. **Use current rig** starts enabled and looks for exactly one armature ending in `_Export`. For a different file or armature name, disable it and choose **Saved rig** and **Export rig**. Use the exact armature object name. Motion shares these fields.
2. Set **Actor name** or leave it blank to derive the name from the armature without `_Export`. The normalized key starts with a letter and has up to 48 characters. Confirm **Project** and the displayed destination.
3. Keep **Check Parallax skeleton** enabled for a compatible 65-bone rig. The exporter checks the exported GLB against the selected armature hierarchy and strips the `mixamorig:` or `mixamorig_` prefix in the exported copy so animation tracks resolve. For a different skinned rig, turn this check off to preserve its own bone names. This does not retarget motion to that skeleton.
4. **Use shared texture finishing** mirrors the Texture Finishing switch. With finishing on, select **Preview Actor Before / After**, then **View Comparison**. Use a supported Base Color image and active UVs, or disable finishing to preserve the existing materials.
5. Click **Create Godot Actor**. Use **Open Actors folder** after completion. Drag the generated scene into your Godot level.

```text
Clerk (Node3D)                     ← add your scripts here
└── Model (instanced clerk.glb)    ← replaceable skin and skeleton
```

**Update Godot Actor** appears for an existing target and asks for confirmation. It saves the previous model under `.parallax_backups/<key>_<timestamp>.glb.bak` in the project root, replaces the GLB and keeps the scene. A missing scene is created. If the scene references a different GLB, choose another name. To restore a backup, copy it to the original GLB path and restore the original filename. Consider adding `.parallax_backups/` to your project’s Git ignore rules.

## Motion export

Turn a skeletal animation into a Godot Animation resource for the shared skeleton. Select the saved **Target rig** .blend and **Export rig** armature in Parallax Motion for either source mode. The exporter reads the target rest pose from that file. Use a separate output filename for each character.

### Source A · Motion file

Choose an animated **FBX, BVH, GLB or glTF** in the Animation file field. Use a file with exactly one armature. Selecting a file suggests an animation name from its filename.

Leave **Action** blank for the active take. To select a different take, enter its exact imported Blender action name. The exporter uses that action’s frame range. If unsure, import a copy in Blender and check the Action Editor.

### Source B · Blender rig

Choose a **Target rig** .blend, or save your scene and click **Use current saved file** to fill the path. Check **Export rig** separately. Its default is `Character_Export`. Enter the skinned armature’s actual name, such as `Clerk_Export`.

Set the timeline start and end frames before saving. This mode samples the evaluated skeleton over that saved range. Include at least two frames. At 24 fps, frames 1 through 25 span one second.

| Output setting | What to choose |
| --- | --- |
| Animation name | Starts as first_take. Check the lowercase .tres filename shown in the panel. Spaces become underscores. Choose a new name for each revision. |
| Godot folder | Choose an existing folder. Before project setup, the release defaults to your home directory. Choose a project folder if Godot should discover the file. |
| Loop | Off by default. Enable for a repeating idle or walk. It flags playback to repeat. Match the endpoints yourself for a seamless loop. |
| Keep horizontal travel | Off by default. Leave off when gameplay moves the actor. Enable to retain horizontal hip displacement. Vertical motion remains in either mode. |

Click **Export to Godot**, then **Open output folder**. The file contains 65 rotation tracks and a Hips position track. Follow the playback steps below. The export does not assign the clip to gameplay.

> For a walking loop driven by game code, try `walk_test_01` with Loop on and Keep horizontal travel off. Check foot contact and the loop seam at normal speed.

### Play a clip in Godot

1. Open the actor scene and locate the imported Skeleton3D. Add an AnimationPlayer to the editable scene.
2. Set the player’s **Root Node** to the parent of Skeleton3D. The exported tracks use paths such as `Skeleton3D:Hips`. If you renamed that node, adapt the track paths.
3. In the Animation panel, open **Manage Animations**, create or choose a library, and load the exported `.tres` as an animation. Select it and press Play.
4. Check feet, arm position and the loop seam. Clips target the selected target rig’s rest axes and bone names. A different skeleton needs its own retargeting step.

## Retargeting and calibration

Retargeting transfers motion between skeletons. Test the default mapping first, then change only the settings that address a visible issue.

**Align arm rest pose** appears in Motion file mode and starts on. It matches shoulder-to-elbow and elbow-to-wrist directions separately. Turn it off to keep the source rest offsets if a tested capture already lines up.

**Arm clearance (deg)** defaults to 0 and ranges from −8 to 15. Positive values swing relaxed arms outward. Negative values draw them in. The adjustment fades as arms rise, bend or cross. Try 2° first, then check a gesture as well as an idle.

### Expand Retargeting options

**Bone map** accepts a JSON file. Leave it empty for automatic matching. The matcher ignores case, strips namespaces and recognizes common Mixamo prefixes. For exceptions, put the game bone on the left and the exact source bone on the right.

> `{"Hips":"pelvis", "LeftArm":"upper_arm.L", "RightArm":"upper_arm.R"}`**Example partial map. Replace the values with names from your own armature. Unlisted bones still use automatic matching.

**Required bones** are Hips, Head and Spine, plus Left and Right versions of Arm, ForeArm, Hand, UpLeg, Leg and Foot. For example, the upper left leg is `LeftUpLeg`. Check the export log for unmapped optional bones.

**Calibrate from T-pose** starts off. Turn it on when the source has a known neutral pose that describes the character better than its stored rest pose. Set **T-pose frame** to that frame within the export range. It defaults to 1.

> Calibration uses the chosen pose as a reference and keeps the full frame range. It does not trim a leading T-pose. Clear any old map and calibration settings when switching sources, even if the options are collapsed.

## Troubleshooting

Read the status under the active panel first. If the message is abbreviated, check Blender’s system console for the background job’s error.

| Symptom | What to check |
| --- | --- |
| Missing sidebar | Hover over the 3D Viewport and press N. Confirm that Parallax Tools is enabled and the installed ZIP contains parallax_motion/__init__.py. |
| Mesh selection rejected | Switch to Object Mode. Deselect all objects, then select only the intended meshes. Inspect each for modifiers, shape keys, armature links and missing faces. |
| Texture looks unchanged | Enable finishing. Check active UVs and a direct image link to Principled Base Color. Reload missing images. Static export preserves unsupported materials. Actor finishing needs a supported texture. |
| No shading in creases | For static assets, tiled, mapped or overlapping UVs can skip local occlusion. Use unique UVs within the 0–1 square if you need geometry-specific shading. |
| Godot rejects the folder | Choose the folder containing project.godot and run Set up folders again. Check write permissions and the project-relative paths. |
| File already exists | Choose a fresh name for static GLBs, rig files or motion clips. A .glb.import sidecar also protects a static destination. Only Actor offers a controlled update. |
| Auto Rig fails | Check the Rigodotify five-finger template, the selected mesh alignment, facing and T-pose. Check for detached parts if points are unweighted. |
| Actor panel stops early | Save the file with one _Export armature, or turn off Use current rig and specify a saved rig and exact export armature. Check that meshes are skinned to it. |
| Motion fails or twists | Verify one armature, the exact action, a nonempty frame range, source up axis and bone map. Test with calibration off before selecting a neutral frame. |
| Actor moves twice | Disable Keep horizontal travel if game code moves the actor. Compare a short clip with and without arm clearance if sleeves drift outward. |

### Before replacing an in-game asset

Verify scale, orientation, material appearance and collision in the target scene. For a character, play an idle and a reach. Confirm that existing scripts and interaction points still work.

## Build and compatibility

The package script includes the Python modules and a copy of the license. Use `python package_addon.py --project "/path/to/project"` only for a personal build with a prefilled project path. Omit the flag for a shareable ZIP.

The 1.7 workflow was checked in Blender 5.2.1 and Godot 4.8 on Windows. Other versions and platforms may differ.

## License

Copyright © 2026 Parallax.Rat.

Parallax Tools is free software. You may redistribute it and modify it under the [GNU General Public License](LICENSE) as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version (**GPL-3.0-or-later**).

This program is distributed without any warranty, including the implied warranties of merchantability or fitness for a particular purpose. See [LICENSE](LICENSE) for the full terms.
