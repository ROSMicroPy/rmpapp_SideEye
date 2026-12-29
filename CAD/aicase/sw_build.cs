using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;
public class NativeCaseBuilder {
 static ISldWorks sw; static IModelDoc2 doc; static string root; static StreamWriter log;
 static void Log(string s) { Console.WriteLine(s); log.WriteLine(s); log.Flush(); }
 static void New(string name) { doc=(IModelDoc2)sw.NewDocument("C:\\ProgramData\\SOLIDWORKS\\SOLIDWORKS 2026\\templates\\Part.PRTDOT",0,0,0); doc.SetTitle2(name); }
 static void Sketch(string name, Action<ISketchManager> draw) {
  doc.ClearSelection2(true); if(!doc.Extension.SelectByID2("Front Plane","PLANE",0,0,0,false,0,null,0)) throw new Exception("Plane selection");
  ISketchManager s=doc.SketchManager; s.InsertSketch(true); s.AddToDB=true; draw(s); s.AddToDB=false;
  IFeature f=(IFeature)s.ActiveSketch; f.Name=name+" profile"; s.InsertSketch(true); doc.ClearSelection2(true); f.Select2(false,0);
 }
 static void Rect(ISketchManager s,double w,double h,double x=0,double y=0) {
  double a=(x-w/2)/1000,b=(y-h/2)/1000,c=(x+w/2)/1000,d=(y+h/2)/1000;
  s.CreateLine(a,b,0,c,b,0);s.CreateLine(c,b,0,c,d,0);s.CreateLine(c,d,0,a,d,0);s.CreateLine(a,d,0,a,b,0);
 }
 static void Circle(ISketchManager s,double r,double x,double y) { s.CreateCircleByRadius(x/1000,y/1000,0,r/1000); }
 static void Rounded(ISketchManager s) {
  s.CreateLine(-.018,-.033,0,.018,-.033,0); s.CreateArc(.018,-.030,0,.018,-.033,0,.021,-.030,0,1);
  s.CreateLine(.021,-.030,0,.021,.030,0); s.CreateArc(.018,.030,0,.021,.030,0,.018,.033,0,1);
  s.CreateLine(.018,.033,0,-.018,.033,0); s.CreateArc(-.018,.030,0,-.018,.033,0,-.021,.030,0,1);
  s.CreateLine(-.021,.030,0,-.021,-.030,0); s.CreateArc(-.018,-.030,0,-.021,-.030,0,-.018,-.033,0,1);
 }
 static IFeature Extrude(string name,double z,double depth,bool cut,Action<ISketchManager> draw) {
  Sketch(name,draw); IFeature f;
  if(cut) f=doc.FeatureManager.FeatureCut4(true,false,true,0,0,depth/1000,0,false,false,false,false,0,0,false,false,false,false,false,true,true,false,false,false,3,z/1000,false,false);
  else f=doc.FeatureManager.FeatureExtrusion3(true,false,false,0,0,depth/1000,0,false,false,false,false,0,0,false,false,false,false,true,true,true,3,z/1000,false);
  if(f==null) throw new Exception("Failed feature "+name); f.Name=name; Log(name); return f;
 }
 static void Fasteners(ISketchManager s,double r) { foreach(double x in new double[]{-16.5,16.5}) foreach(double y in new double[]{-28.5,28.5}) Circle(s,r,x,y); }
 static double[] Bounds(IBody2 b) { double x,y,z; double[] a=new double[6]; b.GetExtremePoint(-1,0,0,out x,out y,out z);a[0]=x*1000;b.GetExtremePoint(0,-1,0,out x,out y,out z);a[1]=y*1000;b.GetExtremePoint(0,0,-1,out x,out y,out z);a[2]=z*1000;b.GetExtremePoint(1,0,0,out x,out y,out z);a[3]=x*1000;b.GetExtremePoint(0,1,0,out x,out y,out z);a[4]=y*1000;b.GetExtremePoint(0,0,1,out x,out y,out z);a[5]=z*1000;return a; }
 static IBody2 Body(IModelDoc2 d) { object[] a=(object[])((IPartDoc)d).GetBodies2(0,false); if(a==null||a.Length!=1) throw new Exception("Expected one body");return (IBody2)a[0]; }
 static void Save(string name) {
  doc.ForceRebuild3(false); Log("Bounds mm: "+string.Join(",",Bounds(Body(doc))));
  Log("Volume mm3: "+((double[])Body(doc).GetMassProperties(1))[3]*1e9);
  Log("External references: "+doc.Extension.ListExternalFileReferencesCount());
  doc.ShowNamedView2("*Isometric",7);doc.ViewZoomtofit2(); int e=0,w=0;
  if(!doc.Extension.SaveAs(Path.Combine(root,name+".sldprt"),0,1,null,ref e,ref w))throw new Exception("Save error "+e);
  Validate(name);
 }
 static IModelDoc2 Import(string file) {
  int e=0; IModelDoc2 d=sw.LoadFile4(Path.Combine(root,file),"r",null,ref e); if(d==null)throw new Exception("Import failed "+file+" "+e);return d;
 }
 static void Validate(string name) {
  IBody2 actual=(IBody2)Body(doc).Copy(); IModelDoc2 source=Import(name+".step"); IBody2 expected=(IBody2)Body(source).Copy();
  Log(name+" original volume mm3: "+((double[])expected.GetMassProperties(1))[3]*1e9);
  for(int i=0;i<2;i++) { int err=0; IBody2 a=(IBody2)(i==0?actual:expected).Copy(),b=(IBody2)(i==0?expected:actual).Copy();object[] remainder=(object[])a.Operations2(15902,b,out err);double v=0;if(remainder!=null)foreach(IBody2 item in remainder)v+=((double[])item.GetMassProperties(1))[3]*1e9;Log(name+" difference "+i+" mm3="+v+" boolean status="+err); }
  sw.CloseDoc(source.GetTitle()); int status=0; sw.ActivateDoc3(doc.GetTitle(),false,0,ref status);
 }
 static void Back() {
  New("Native back"); Extrude("Cover plate - 2.5 mm",22,2.5,false,Rounded);
  Extrude("Locating lip - 1.5 mm wall",20,2,false,s=>{Rect(s,37.4,61.4);Rect(s,34.4,58.4);});
  Extrude("Lip boss clearances - R4.3",19,3,true,s=>Fasteners(s,4.3));
  Extrude("Screw clearance holes - diameter 2.8",20,5,true,s=>Fasteners(s,1.4));
  Extrude("Screw counterbores - diameter 5.2",23.2,1.3,true,s=>Fasteners(s,2.6));
  Extrude("Ventilation slots - 18 x 2",21.5,4,true,s=>{foreach(double y in new double[]{-23,-17,-11,-5}) Rect(s,18,2,0,y);});
  Save("back");
 }
 static void ExtractClearances() {
  int mapping=sw.GetUserPreferenceIntegerValue(579);
  try {
   sw.SetUserPreferenceIntegerValue(579,(int)swImportNeutralAssemblyStructureMapping_e.swImportNeutralAssemblyStructureMapping_MultibodyPart);
   Log("Importing board for numeric clearance measurements");
   IModelDoc2 board=Import("LicheeRV_Nano_W_Step.step");
   Log("Imported document type "+board.GetType());
   object[] bodies=(object[])((IPartDoc)board).GetBodies2(0,false); Log("Board bodies: "+bodies.Length);
   using(StreamWriter w=new StreamWriter(Path.Combine(root,"component_clearances.csv"))) {
    w.WriteLine("xmin,ymin,zmin,xmax,ymax,zmax");
    foreach(IBody2 b in bodies) { double[] q=Bounds(b); double[] a={-q[4],q[0]-12,q[2]+12.35,-q[1],q[3]-12,q[5]+12.35};
     if(Math.Abs((a[3]-a[0])-22.86)<.1 && Math.Abs((a[4]-a[1])-35.56)<.1 && Math.Abs((a[5]-a[2])-1)<.01) {Log("Skipped PCB");continue;}
     for(int i=0;i<3;i++){a[i]-=.2;a[i+3]+=.2;} w.WriteLine(string.Join(",",a));
    }
   }
   sw.CloseDoc(board.GetTitle());
  } finally {sw.SetUserPreferenceIntegerValue(579,mapping);}
 }
 static void Front() {
  New("Native front");
  Extrude("Outer shell - R3 corners",0,22,false,Rounded);
  Extrude("Interior cavity - 2 mm walls and face",2,22,true,s=>Rect(s,38,62));
  Extrude("Camera aperture - diameter 14",0,3,true,s=>Circle(s,7,0,-12));
  Extrude("ToF aperture - 12.7 x 5.7",0,3,true,s=>Rect(s,12.7,5.7,0,16));
  double[][] boards={new double[]{22.86,35.56,-8.571,12.35},new double[]{25,25,16,4.5}};
  for(int i=0;i<2;i++) {double bw=boards[i][0],bh=boards[i][1],cy=boards[i][2],seat=boards[i][3];string n=i==0?"Core board":"ToF board";
   Extrude(n+" support shelves",2,seat-2,false,s=>{foreach(double sign in new double[]{-1,1})Rect(s,2.5,bh+1,sign*(bw/2-.5),cy);});
   Extrude(n+" side retainers",2,seat,false,s=>{foreach(double sign in new double[]{-1,1})Rect(s,1.5,bh+1,sign*(bw/2+1),cy);});
   Extrude(n+" end stops",2,seat,false,s=>{foreach(double sign in new double[]{-1,1})foreach(double x in new double[]{-bw/2+4,bw/2-4})Rect(s,5,1.5,x,cy+sign*(bh/2+1));});
  }
  Extrude("Four screw bosses - diameter 8",2,20,false,s=>Fasteners(s,4));
  Extrude("Blind screw pilots - diameter 2.1 depth 10",12,10,true,s=>Fasteners(s,1.05));
  IModeler modeler=(IModeler)sw.GetModeler(); int number=0,cutCount=0;
  foreach(string line in File.ReadAllLines(Path.Combine(root,"component_clearances.csv"))) {
   if(line.StartsWith("xmin"))continue;number++; double[] a=Array.ConvertAll(line.Split(','),Double.Parse);
   double w=a[3]-a[0],h=a[4]-a[1],d=a[5]-a[2],x=(a[0]+a[3])/2,y=(a[1]+a[4])/2;
   if(Math.Abs(w-23.26)<.1 && Math.Abs(h-35.96)<.1 && Math.Abs(d-1.4)<.01) {Log("Skipped PCB envelope");continue;}
   IBody2 tool=modeler.CreateBodyFromBox3(new double[]{x/1000,y/1000,a[2]/1000,0,0,1,w/1000,h/1000,d/1000});
   int err=0; object[] intersections=(object[])((IBody2)Body(doc).Copy()).Operations2(15901,tool,out err);
   double volume=0;if(intersections!=null)foreach(IBody2 b in intersections)volume+=((double[])b.GetMassProperties(1))[3]*1e9;
   if(volume>1e-7) {Extrude("Component clearance "+number, a[2],d,true,s=>Rect(s,w,h,x,y));cutCount++;}
  }
  Log("Clearance cut count: "+cutCount);
  // Lower tunnel edge measured from the original front STEP; all values are embedded.
  double tunnelMin=1.855051150076,tunnelMax=34;
  Extrude("USB plug access - 12 x 7",10.85,7,true,s=>Rect(s,12,tunnelMax-tunnelMin,0,(tunnelMin+tunnelMax)/2));
  Save("front");
 }
 static void Audit() {
  foreach(string name in new string[]{"back","front"}) {
   string path=Path.Combine(root,name+".sldprt");IModelDoc2 open=(IModelDoc2)sw.GetOpenDocumentByName(path);if(open!=null)sw.CloseDoc(open.GetTitle());
   int e=0,w=0;doc=sw.OpenDoc6(path,1,1,"",ref e,ref w);if(doc==null)throw new Exception("Reopen error "+e);
   doc.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swUnitSystem,(int)swUnitSystem_e.swUnitSystem_MMGS);
   Log("PART "+name+"; reopened from disk; rebuild="+doc.ForceRebuild3(false));
   Log("Solid body check: "+Body(doc).Check2());
   Log("External reference count: "+doc.Extension.ListExternalFileReferencesCount());
   object[] deps=doc.Extension.GetDependencies(true,true,false,false,false) as object[];Log("Dependency entries: "+(deps==null?0:deps.Length));
   int extrusions=0,sketches=0;
   for(IFeature f=(IFeature)doc.FirstFeature();f!=null;f=(IFeature)f.GetNextFeature()) {
    string t=f.GetTypeName2(); if(t=="ICE")t=f.GetTypeName(); if(t=="Imported"||t=="BaseBody")throw new Exception("Unexpected imported feature");
    int err=f.GetErrorCode();if(err!=0)Log("Feature status "+f.Name+": "+err);
    if(t=="Boss"||t=="Cut"||t=="Extrusion"||t=="BossThin"||t=="CutThin")extrusions++;
    for(IFeature sub=(IFeature)f.GetFirstSubFeature();sub!=null;sub=(IFeature)sub.GetNextSubFeature())if(sub.GetTypeName2()=="ProfileFeature")sketches++;
    Log("Feature: "+f.Name+" ["+t+"]");
   }
   Log("Extruded features: "+extrusions+"; absorbed sketches: "+sketches);
   Validate(name);doc.ShowNamedView2("*Isometric",7);doc.ViewZoomtofit2();doc.Save3(1,ref e,ref w);Log("Save status: "+e+", warnings: "+w);
  }
 }
 public static void Run(string folder,string mode) {
  root=folder; log=new StreamWriter(Path.Combine(root,mode=="Validate"?"native_validation.txt":"native_build.log"));
  sw=(ISldWorks)Marshal.GetActiveObject("SldWorks.Application");
  Log("Version: "+sw.RevisionNumber());
  bool interconnect=sw.GetUserPreferenceToggle(691);
  try { sw.SetUserPreferenceToggle(691,false); if(mode=="Validate")Audit();else {
   if(File.Exists(Path.Combine(root,"front.sldprt"))||File.Exists(Path.Combine(root,"back.sldprt")))throw new Exception("Output parts already exist; move them before rebuilding.");
   Back();if(!File.Exists(Path.Combine(root,"component_clearances.csv")))ExtractClearances();Front();
  }} finally { sw.SetUserPreferenceToggle(691,interconnect);log.Dispose(); }
 }
}
