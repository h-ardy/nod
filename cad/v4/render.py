import sys, numpy as np, trimesh, cadquery as cq, vtk
sys.path.insert(0, '/root/v3')
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
import nod_desk as n
def tm(shape, tol=0.03):
    v, f = shape.val().tessellate(tol, 0.2)
    return trimesh.Trimesh([[p.x, p.y, p.z] for p in v], f)
def actor(mesh, color, opacity=1.0):
    pts = vtk.vtkPoints(); pts.SetData(numpy_to_vtk(np.asarray(mesh.vertices, float), deep=True))
    faces = np.hstack([np.full((len(mesh.faces),1),3), mesh.faces]).astype(np.int64).ravel()
    cells = vtk.vtkCellArray(); cells.SetCells(len(mesh.faces), numpy_to_vtkIdTypeArray(faces, deep=True))
    pd = vtk.vtkPolyData(); pd.SetPoints(pts); pd.SetPolys(cells)
    nm = vtk.vtkPolyDataNormals(); nm.SetInputData(pd); nm.SetFeatureAngle(35); nm.Update()
    m = vtk.vtkPolyDataMapper(); m.SetInputConnection(nm.GetOutputPort())
    a = vtk.vtkActor(); a.SetMapper(m); a.GetProperty().SetColor(*color); a.GetProperty().SetOpacity(opacity)
    a.GetProperty().SetSpecular(0.25); a.GetProperty().SetSpecularPower(20)
    return a
def render(actors, cam_pos, focal, up, out, size=(1000, 900)):
    r = vtk.vtkRenderer(); r.SetBackground(0.914, 0.902, 0.875)
    for a in actors: r.AddActor(a)
    w = vtk.vtkRenderWindow(); w.SetOffScreenRendering(1); w.AddRenderer(r); w.SetSize(*size)
    c = r.GetActiveCamera(); c.SetPosition(*cam_pos); c.SetFocalPoint(*focal); c.SetViewUp(*up); c.SetViewAngle(24)
    r.ResetCameraClippingRange(); w.Render()
    g = vtk.vtkWindowToImageFilter(); g.SetInput(w); g.Update()
    wr = vtk.vtkPNGWriter(); wr.SetFileName(out); wr.SetInputConnection(g.GetOutputPort()); wr.Write()
dark, lidc, capc = (0.16,0.165,0.18), (0.2,0.205,0.22), (0.85,0.47,0.34)
S, L, C = tm(n.make_shell()), tm(n.make_lid()), tm(n.make_keycap())
P = n.parts()
col = {"screen": (0.25,0.4,0.62), "battery": (0.75,0.76,0.78), "switch": (0.8,0.56,0.45), "xiao": (0.2,0.55,0.35),
       "header": (0.1,0.1,0.1), "dupont": (0.88,0.48,0.31), "wire": (0.36,0.55,0.94), "plug": (0.36,0.55,0.94), "solder": (0.6,0.6,0.6), "usb": (0.55,0.5,0.1)}
ghost = []
for k, v in P.items():
    if k.startswith("usb cable"): continue
    c = next(cv for ck, cv in col.items() if ck in k)
    ghost.append(actor(tm(v), c, 0.55 if "wire" in k or "zone" in k else 1.0))
# glass seen through the window
glass = actor(tm(n.tilted(-9.2, 9.2, n.BORDER_BOT + 2.7, n.BORDER_BOT + 36.1, n.WALL - 0.3, n.WALL)), (0.05,0.05,0.06))
f = (0, 40, 24)
render([actor(S,dark), actor(L,lidc), actor(C,capc), glass], (170,-150,120), f, (0,0,1), "render_front.png")
render([actor(S,dark), actor(L,lidc), actor(C,capc), glass], (-140,230,110), f, (0,0,1), "render_back.png")
render([actor(S,dark), actor(C,capc)] + ghost, (260,60,60), f, (0,0,1), "render_open.png")
print("ok")
