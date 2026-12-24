using System;
using System.Diagnostics;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

// This process lives outside the workspace job and keeps the original desktop open.
static class NativeGuard {
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern IntPtr OpenDesktop(string name,uint flags,bool inherit,uint access);
    [DllImport("user32.dll")] static extern IntPtr OpenInputDesktop(uint flags,bool inherit,uint access);
    [DllImport("user32.dll")] static extern bool CloseDesktop(IntPtr h);
    [DllImport("user32.dll")] static extern bool SwitchDesktop(IntPtr h);
    [DllImport("user32.dll")] static extern bool SetThreadDesktop(IntPtr h);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern bool GetUserObjectInformation(IntPtr h,int index,StringBuilder buf,int size,out int needed);
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr hwnd,int id,uint mods,uint key);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr hwnd,int id);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    static readonly ManualResetEvent ready=new ManualResetEvent(false), leave=new ManualResetEvent(false);
    static readonly Stopwatch clock=Stopwatch.StartNew();
    static volatile bool registered, finished;
    static long pulse, deadline;
    static IntPtr dest;
    static string Name(IntPtr h) {
        var b=new StringBuilder(256);int n;
        return h!=IntPtr.Zero && GetUserObjectInformation(h,2,b,512,out n)?b.ToString():"";
    }
    static string Current() {
        IntPtr h=OpenInputDesktop(0,false,1);
        try{return Name(h);}finally{if(h!=IntPtr.Zero)CloseDesktop(h);}
    }
    sealed class ExitBar:Form {
        readonly Button back=new Button();
        readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
        public ExitBar() {
            FormBorderStyle=FormBorderStyle.FixedToolWindow;
            TopMost=true;ShowInTaskbar=false;StartPosition=FormStartPosition.Manual;
            Location=new Point(20,16);ClientSize=new Size(340,46);
            Text="DeskPilot · 原生接管";
            back.Dock=DockStyle.Fill;back.Text="返回原桌面   Ctrl + Alt + F11";
            back.BackColor=Color.FromArgb(8,105,92);back.ForeColor=Color.White;
            back.FlatStyle=FlatStyle.Flat;back.Font=new Font("Microsoft YaHei UI",10);
            back.Click+=delegate{leave.Set();};Controls.Add(back);
            timer.Interval=200;
            timer.Tick+=delegate{
                Interlocked.Exchange(ref pulse,clock.ElapsedMilliseconds);
                if(finished){timer.Stop();Close();return;}
                long end=Interlocked.Read(ref deadline);
                if(end>0){
                    var remaining=Math.Max(0,(end-clock.ElapsedMilliseconds+999)/1000);
                    back.Text="返回原桌面   Ctrl + Alt + F11   ·   "+remaining+" 秒";
                    if(remaining==0)leave.Set();
                }
            };
        }
        protected override void OnShown(EventArgs e) {
            base.OnShown(e);
            registered=RegisterHotKey(Handle,1,3,0x7A);
            Interlocked.Exchange(ref pulse,clock.ElapsedMilliseconds);
            timer.Start();ready.Set();
        }
        protected override void WndProc(ref Message m){
            if(m.Msg==0x312 && m.WParam.ToInt32()==1)leave.Set();
            base.WndProc(ref m);
        }
        protected override void OnFormClosing(FormClosingEventArgs e){
            leave.Set();
            if(!finished && e.CloseReason==CloseReason.UserClosing){e.Cancel=true;return;}
            if(registered)UnregisterHotKey(Handle,1);
            base.OnFormClosing(e);
        }
    }
    static void Ui(){
        try {
            if(!SetThreadDesktop(dest))throw new Exception("SetThreadDesktop");
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
            using(var form=new ExitBar())Application.Run(form);
        }catch(Exception){registered=false;}finally{leave.Set();ready.Set();}
    }
    static void Restore(IntPtr home,string target){
        // Never switch away from the lock screen, UAC or another input desktop.
        for(;;){
            string active=Current();
            if(active.Equals("Default",StringComparison.OrdinalIgnoreCase))return;
            if(active==target)SwitchDesktop(home);
            Thread.Sleep(200);
        }
    }
    static int Run(string[] args) {
        if(args.Length!=3 || !System.Text.RegularExpressions.Regex.IsMatch(args[0],@"^dp[a-f0-9]{12}$"))return 2;
        bool probe=args[2]=="probe";
        if(!probe && args[2]!="take")return 2;
        var parent=Process.GetProcessById(int.Parse(args[1]));
        string target="agentws-"+args[0];
        IntPtr home=OpenInputDesktop(0,false,0x101);
        if(!Name(home).Equals("Default",StringComparison.OrdinalIgnoreCase))return 3;
        dest=OpenDesktop(target,0,false,0x1C7);
        if(Name(dest)!=target)return 4;
        var thread=new Thread(Ui);thread.SetApartmentState(ApartmentState.MTA);
        thread.IsBackground=true;thread.Start();
        bool switched=false;
        try{
            if(!ready.WaitOne(5000)||!registered||leave.WaitOne(0))return 5;
            if(probe){
                long prev=Interlocked.Read(ref pulse);Thread.Sleep(650);
                return Interlocked.Read(ref pulse)>prev && !leave.WaitOne(0)?0:5;
            }
            if(parent.HasExited || !Current().Equals("Default",StringComparison.OrdinalIgnoreCase))return 3;
            Interlocked.Exchange(ref deadline,clock.ElapsedMilliseconds+120000);
            switched=SwitchDesktop(dest);
            if(!switched)return 6;
            while(!leave.WaitOne(150)){
                if(parent.HasExited || clock.ElapsedMilliseconds>=Interlocked.Read(ref deadline)
                   || clock.ElapsedMilliseconds-Interlocked.Read(ref pulse)>2500)break;
                if(Current()!=target)break;
            }
            return 0;
        }finally{
            if(switched)Restore(home,target);
            finished=true;thread.Join(1200);
            CloseDesktop(home);CloseDesktop(dest);
        }
    }
    static int Main(string[] args){
        try{
            SetProcessDPIAware();
            bool acquired;
            using(var mutex=new Mutex(true,@"Local\DeskPilotNativeTakeover",out acquired)){
                if(!acquired)return 7;
                return Run(args);
            }
        }catch(Exception){return 8;}
    }
}
