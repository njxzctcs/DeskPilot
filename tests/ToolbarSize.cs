using System;
using System.Windows.Forms;
using System.Drawing;
using System.Reflection;
class TestSize{
 static void Main(){
 var flags=BindingFlags.Instance|BindingFlags.NonPublic;
 var t=typeof(NativeGuard).GetNestedType("ExitBar",BindingFlags.NonPublic);
 using(var f=(Form)Activator.CreateInstance(t)){
 foreach(int w in new[]{800,1280,1920,3840})foreach(float dpi in new[]{1f,1.5f,2f})foreach(int scale in new[]{100,125,150}){
 t.GetField("dpi",flags).SetValue(f,dpi);
 t.GetField("percent",flags).SetValue(f,scale);
 t.GetMethod("Fit",flags).Invoke(f,new object[]{new Rectangle(0,0,w,Math.Max(600,w*9/16))});
 var tools=(FlowLayoutPanel)t.GetField("tools",flags).GetValue(f);
 tools.PerformLayout();
 var shot=(Button)t.GetField("shot",flags).GetValue(f);
 if(!f.ClientRectangle.Contains(shot.Bounds))throw new Exception("shot");

 foreach(Control c in tools.Controls)
 if(!tools.ClientRectangle.Contains(c.Bounds))throw new Exception(w+" "+dpi+" "+scale+" "+c.Text+" "+c.Bounds+" "+tools.ClientRectangle);
 if(scale==125&&dpi==1.5f)Console.Error.WriteLine(w+" "+f.ClientSize);
 }
 }
 foreach(bool fail in new[]{false,true}){
 var img=new Bitmap(32,19);
 img.SetPixel(2,3,Color.Blue);
 bool called=false,done=false;
 Action<Image> fake=delegate(Image frame){
 called=true;
 if(fail)throw new InvalidOperationException();
 if(System.Threading.Thread.CurrentThread.GetApartmentState()!=System.Threading.ApartmentState.STA||
 ((Bitmap)frame).GetPixel(2,3).ToArgb()!=Color.Blue.ToArgb())throw new Exception();
 };
 Action<bool> finish=delegate(bool ok){done=ok!=fail;};
 var worker=(System.Threading.Thread)t.GetMethod("CopyFrame",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{img,fake,finish});
 if(!worker.Join(3000)||!called||!done)throw new Exception("image copy");
 }
 Console.Error.WriteLine("36 layouts + mock clipboard success/failure passed");
 }
}
