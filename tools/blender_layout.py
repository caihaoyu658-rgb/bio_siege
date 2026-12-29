"""Set an initial asset-review view for the generated Blender projects."""
import bpy,math
from mathutils import Vector,Euler
from pathlib import Path
def arrange(name):
    roster=name in ('Characters','Equipment')
    for screen in bpy.data.screens:
        if screen.name!='Layout':continue
        for area in screen.areas:
            if area.type!='VIEW_3D':continue
            view=area.spaces.active
            view.overlay.show_floor=False
            view.overlay.show_axis_x=False
            view.overlay.show_axis_y=False
            view.overlay.show_cursor=False
            view.shading.type='MATERIAL'
            view.shading.studio_light='studio.exr'
            view.shading.studiolight_rotate_z=.55
            view.shading.studiolight_background_alpha=0
            v=view.region_3d
            if roster:
                v.view_location=Vector((4,2,.85) if name=='Characters' else (4,3,0))
                v.view_distance=10.6 if name=='Characters' else 11.7
                v.view_rotation=Euler((math.radians(57 if name=='Characters' else 42),0,math.pi if name=='Characters' else math.pi/2)).to_quaternion()
                v.view_perspective='ORTHO'
            else:
                v.view_location=Vector((0,0,3))
                v.view_rotation=Euler((math.radians(57),0,math.radians(20))).to_quaternion()
                v.view_distance=29
                v.view_perspective='PERSP'
                view.lens=31
    bpy.context.preferences.filepaths.save_version=0

if __name__=='__main__':
    for path in (Path(__file__).resolve().parents[1]/'art/blender').glob('*.blend'):
        if path.stem not in ('Characters','Equipment','solstice','warehouse','greenhouse','lab','dock','crown','astral','forge'):
            continue
        bpy.ops.wm.open_mainfile(filepath=str(path))
        arrange(path.stem)
        bpy.ops.wm.save_as_mainfile(filepath=str(path),compress=True)
