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
    [StructLayout(LayoutKind.Sequential)]
    struct InputInfo { public uint size, tick; }
    [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref InputInfo info);
    static volatile int minutes=10;
    static long Limit(long now,int n){return n==0?long.MaxValue:now+n*60000L;}
    sealed class Crop:Form {
        readonly Bitmap image;
        Point start;
        bool drawing;
        public Rectangle selection;
        public Crop(Bitmap frame,Rectangle area){
            image=frame;FormBorderStyle=FormBorderStyle.None;StartPosition=FormStartPosition.Manual;
            Bounds=area;TopMost=true;DoubleBuffered=true;ShowInTaskbar=false;Cursor=Cursors.Cross;
            KeyPreview=true;
            KeyDown+=delegate(object o,KeyEventArgs e){
                if(e.KeyCode==Keys.Escape)DialogResult=DialogResult.Cancel;
                if(e.KeyCode==Keys.Enter&&selection.Width>1&&selection.Height>1)DialogResult=DialogResult.OK;
            };
        }
        static Rectangle Box(Point a,Point b,Rectangle bounds){
            return Rectangle.Intersect(bounds,Rectangle.FromLTRB(Math.Min(a.X,b.X),Math.Min(a.Y,b.Y),Math.Max(a.X,b.X),Math.Max(a.Y,b.Y)));
        }
        protected override void OnMouseDown(MouseEventArgs e){
            if(e.Button==MouseButtons.Right){DialogResult=DialogResult.Cancel;return;}
            if(selection.Contains(e.Location)&&selection.Width>1&&selection.Height>1){
                if(e.Clicks==2)DialogResult=DialogResult.OK;
                return;
            }
            start=e.Location;drawing=Capture=true;selection=Rectangle.Empty;Invalidate();
        }
        protected override void OnMouseMove(MouseEventArgs e){
            if(drawing){selection=Box(start,e.Location,ClientRectangle);Invalidate();}
        }
        protected override void OnMouseUp(MouseEventArgs e){
            if(drawing){selection=Box(start,e.Location,ClientRectangle);drawing=Capture=false;Invalidate();}
        }
        protected override void OnPaint(PaintEventArgs e){
            var g=e.Graphics;
            g.DrawImageUnscaled(image,0,0);
            using(var shade=new SolidBrush(Color.FromArgb(120,8,20,29)))g.FillRectangle(shade,ClientRectangle);
            if(selection.Width>0&&selection.Height>0){
                g.DrawImage(image,selection,selection,GraphicsUnit.Pixel);
                using(var pen=new Pen(Color.Turquoise,2))g.DrawRectangle(pen,selection);
            }
            string hint=selection.Width+" × "+selection.Height+"    拖动框选   ·   双击选区或 Enter 复制   ·   Esc 取消";
            TextRenderer.DrawText(g,hint,SystemFonts.MessageBoxFont,new Point(18,16),Color.White,Color.FromArgb(17,45,55));
        }
    }
    sealed partial class ExitBar {
        Button pin,options;
        bool pinned,hasPosition,autoFold,manualFold;
        long away;
        readonly ContextMenuStrip menu=new ContextMenuStrip();
        readonly string settings=System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"DeskPilot","toolbar.txt");
        void SaveSettings(){
            try{
                System.IO.Directory.CreateDirectory(System.IO.Path.GetDirectoryName(settings));
                System.IO.File.WriteAllLines(settings,new[]{percent.ToString(),minutes.ToString(),pinned.ToString(),(Left+Width/2).ToString(),Top.ToString()});
            }catch{status.Text="无法保存工具栏偏好";}
        }
        void LoadSettings(){
            try{
                var a=System.IO.File.ReadAllLines(settings);
                int p=int.Parse(a[0]),m=int.Parse(a[1]);
                if(p>=100&&p<=200&&p%25==0)percent=p;
                if(m==2||m==5||m==10||m==30||m==0)minutes=m;
                pinned=bool.Parse(a[2]);
                var pt=new Point(int.Parse(a[3]),int.Parse(a[4]));
                if(Screen.FromPoint(pt).Bounds.Contains(pt)){Location=pt;hasPosition=true;}
            }catch{}
        }
        void Refit(){
            int center=Left+Width/2;
            var area=Screen.FromControl(this).WorkingArea;
            Fit(area);
            Left=Math.Max(area.Left,Math.Min(center-Width/2,area.Right-Width));
            refreshAt=0;
        }
        void Fold(bool hide,bool automatic){
            collapsed=hide;autoFold=hide&&automatic;manualFold=hide&&!automatic;
            fold.Text=hide?"展开":"收起";away=clock.ElapsedMilliseconds;Refit();
        }
        void Hover(){
            if(menu.Visible||!Enabled||!shot.Enabled||!Visible){away=clock.ElapsedMilliseconds;return;}
            Point p=Cursor.Position;
            bool hot=Bounds.Contains(p)||(p.X>=Left&&p.X<Right&&p.Y==Screen.FromControl(this).Bounds.Top);
            if(hot){
                away=clock.ElapsedMilliseconds;
                if(autoFold&&!manualFold)Fold(false,true);
            }else if(!collapsed&&!pinned&&!address.Focused&&clock.ElapsedMilliseconds-away>2500)Fold(true,true);
        }
        void SetupMenu(){
            pin=Make(pinned?"取消固定":"固定",delegate{
                pinned=!pinned;pin.Text=pinned?"取消固定":"固定";
                Fold(false,false);SaveSettings();
            });
            options=Make("更多",delegate{menu.Show(options,new Point(0,options.Height));});
            pin.AutoSize=options.AutoSize=false;
            menu.Items.Add("区域截图    Ctrl+Alt+A",null,delegate{CaptureMonitor(true);});
            menu.Items.Add("整屏截图    Ctrl+Alt+S",null,delegate{CaptureMonitor(false);});
            menu.Items.Add("启动 EXE",null,delegate{StartExe();});
            menu.Items.Add("撤销应用授权",null,delegate{Send("revoke");});
            var idle=new ToolStripMenuItem("空闲自动返回");
            foreach(int m in new[]{2,5,10,30,0}){
                var item=new ToolStripMenuItem(m==0?"关闭空闲返回":m+" 分钟");
                item.Checked=minutes==m;
                item.Click+=delegate{
                    foreach(ToolStripMenuItem sibling in idle.DropDownItems)sibling.Checked=false;
                    item.Checked=true;minutes=m;SaveSettings();
                };
                idle.DropDownItems.Add(item);
            }
            menu.Items.Add(idle);
            Controls.AddRange(new Control[]{pin,options});
            ResizeEnd+=delegate{
                Refit();var r=Screen.FromControl(this).WorkingArea;
                if(Math.Abs(Top-r.Top)<32)Top=r.Top;
                if(Math.Abs(Left-r.Left)<32)Left=r.Left;
                if(Math.Abs(Right-r.Right)<32)Left=r.Right-Width;
                SaveSettings();
            };
        }
    }

    sealed partial class ExitBar:Form {
        readonly Button back=new Button();
        readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
        readonly FlowLayoutPanel strip=new FlowLayoutPanel();
        readonly FlowLayoutPanel tools=new FlowLayoutPanel();
        readonly TextBox address=new TextBox();
        readonly Label status=new Label();
        readonly System.Web.Script.Serialization.JavaScriptSerializer json=new System.Web.Script.Serialization.JavaScriptSerializer();
        readonly System.IO.StreamReader input=new System.IO.StreamReader(Console.OpenStandardInput(),Encoding.UTF8);
        readonly System.IO.StreamWriter output=new System.IO.StreamWriter(Console.OpenStandardOutput(),new UTF8Encoding(false)){AutoFlush=true};
        string selected="", fingerprint="";
        bool busy,dirty,collapsed;
        long refreshAt;
        Button fold,zoom,shot;
        [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr hwnd,int cmd);
        bool CanCapture(){
            return registered && !finished && !leave.WaitOne(0)
                && Interlocked.Read(ref deadline)>clock.ElapsedMilliseconds
                && dest!=IntPtr.Zero && Name(dest).StartsWith("agentws-dp") && Current()==Name(dest);
        }
        bool clipboardApproved;
        static Thread CopyFrame(Bitmap image,Action<Image> write,Action<bool> done){
            var worker=new Thread(delegate(){
                bool success=false;
                using(image){
                    try{write(image);success=true;}
                    catch(Exception){}
                }
                done(success);
            });
            worker.IsBackground=true;
            worker.SetApartmentState(ApartmentState.STA);
            worker.Start();
            return worker;
        }
        void CaptureMonitor(bool region){
            if(!shot.Enabled||!CanCapture())return;
            if(!clipboardApproved){
                if(MessageBox.Show(this,"此隐藏桌面与日常桌面共用 Windows 剪贴板。截图将替换当前剪贴板内容，其他桌面也可粘贴。不会保存图片文件。是否允许本次接管期间复制截图？",
                    "截图到剪贴板",MessageBoxButtons.YesNo,MessageBoxIcon.Information,
                    MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return;
                clipboardApproved=true;
            }
            if(!CanCapture())return;
            shot.Enabled=false;
            var area=Screen.FromControl(this).Bounds;
            var delay=new System.Windows.Forms.Timer{Interval=220};
            delay.Tick+=delegate{
                delay.Dispose();
                Bitmap frame=null;
                try{
                    if(!CanCapture()){shot.Enabled=true;return;}
                    frame=new Bitmap(area.Width,area.Height,System.Drawing.Imaging.PixelFormat.Format24bppRgb);
                    using(var g=Graphics.FromImage(frame))
                        g.CopyFromScreen(area.Location,Point.Empty,area.Size);
                    if(!CanCapture()){shot.Enabled=true;return;}
                    if(region){
                        using(var crop=new Crop(frame,area)){
                            if(crop.ShowDialog()!=DialogResult.OK||!CanCapture())return;
                            var cut=frame.Clone(crop.selection,frame.PixelFormat);
                            frame.Dispose();frame=cut;
                        }
                    }
                    CopyFrame(frame,delegate(Image image){
                        if(!CanCapture())throw new InvalidOperationException();
                        Clipboard.SetImage(image);
                    },delegate(bool success){
                        string result=success?"截图已复制 · Ctrl + V 粘贴":"复制失败，请重试";
                        try{BeginInvoke((Action)delegate{Text="DeskPilot · "+result;status.Text=result;shot.Enabled=true;});}
                        catch(InvalidOperationException){}
                    });
                    frame=null;
                }catch{Text="DeskPilot · 截图失败";}
                finally{
                    if(frame!=null){frame.Dispose();shot.Enabled=true;}
                    if(!finished)ShowWindow(Handle,4);
                }
            };
            ShowWindow(Handle,0);
            delay.Start();
        }
        int percent=125;
        float dpi;
        void Fit(Rectangle bounds){
            SuspendLayout();
            int maxWidth=bounds.Width-40;
            double scale=Math.Min(dpi*percent/100.0,maxWidth/820.0);
            int h=(int)Math.Round(42*scale), gap=Math.Max(3,h/9);
            Font=new Font("Microsoft YaHei UI",(float)(15*scale),FontStyle.Regular,GraphicsUnit.Pixel);
            int width=Math.Min(maxWidth,(int)(1480*scale));
            int bw=(int)(344*scale);
            back.SetBounds(gap,gap,bw,h);
            fold.SetBounds(back.Right+gap,gap,(int)(74*scale),h);
            zoom.Text=percent+"%";
            zoom.SetBounds(fold.Right+gap,gap,(int)(92*scale),h);
            shot.SetBounds(zoom.Right+gap,gap,(int)(82*scale),h);
            pin.SetBounds(shot.Right+gap,gap,(int)(96*scale),h);
            options.SetBounds(pin.Right+gap,gap,(int)(75*scale),h);
            status.SetBounds(options.Right+gap,gap,Math.Max(0,width-options.Right-2*gap),h);
            status.TextAlign=ContentAlignment.MiddleLeft;
            status.Visible=!collapsed;
            strip.Visible=tools.Visible=!collapsed;
            foreach(Control c in tools.Controls){
                c.Margin=new Padding(gap);
                if(c==address)continue;
                c.Size=new Size(Math.Max(h,TextRenderer.MeasureText(c.Text,Font).Width+4*gap),h);
            }
            int used=0;
            foreach(Control c in tools.Controls)if(c!=address)used+=c.Width+gap*2;
            int avail=width-used-4*gap;
            bool wrap=avail<5*h;
            if(wrap){
                int nav=0;
                for(int i=0;i<4;i++)nav+=tools.Controls[i].Width+gap*2;
                avail=width-nav-4*gap;
            }
            address.Width=Math.Max(h*2,avail);
            address.Margin=new Padding(gap,gap+Math.Max(0,(h-address.Height)/2),gap,gap);
            tools.SetFlowBreak(address,wrap);
            int row=h+gap*2;
            strip.SetBounds(gap,row,width-2*gap,row+SystemInformation.HorizontalScrollBarHeight);
            tools.SetBounds(gap,strip.Bottom,width-2*gap,row*(wrap?2:1)+gap);
            ClientSize=collapsed?new Size(options.Right+gap,row):new Size(width,tools.Bottom);
            Left=Math.Max(bounds.Left,Math.Min(Left,bounds.Right-Width));
            Top=Math.Max(bounds.Top,Math.Min(Top,bounds.Bottom-Height));
            fingerprint="";
            ResumeLayout(true);
        }
        Button Make(string label,Action action){
            var b=new Button{Text=label,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,
                Height=30,Padding=new Padding(4,2,4,2),FlatStyle=FlatStyle.Flat,
                BackColor=Color.White,ForeColor=Color.FromArgb(22,52,65),Margin=new Padding(3)};
            b.FlatAppearance.BorderColor=Color.FromArgb(192,211,218);
            b.Click+=delegate{action();};return b;
        }
        void ShowTabs(object[] rows){
            string stamp=json.Serialize(rows)+selected;
            if(stamp==fingerprint)return;
            fingerprint=stamp;
            bool found=false;
            foreach(System.Collections.Generic.Dictionary<string,object> row in rows)
                if((string)row["id"]==selected)found=true;
            if(!found)selected=rows.Length==0?"":(string)((System.Collections.Generic.Dictionary<string,object>)rows[0])["id"];
            strip.SuspendLayout();
            while(strip.Controls.Count>0)strip.Controls[0].Dispose();
            foreach(System.Collections.Generic.Dictionary<string,object> row in rows){
                string id=(string)row["id"],title=(string)row["title"],url=(string)row["url"];
                if(String.IsNullOrWhiteSpace(title))title=url;
                var b=Make(title.Length>18?title.Substring(0,18)+"…":title,delegate{Send("activate",id);});
                b.UseMnemonic=false;
                if(id==selected){
                    b.BackColor=Color.FromArgb(192,242,228);
                    if(!address.Focused&&!dirty)address.Text=url;
                }
                strip.Controls.Add(b);
                strip.Controls.Add(Make("×",delegate{
                    if(MessageBox.Show(this,"关闭此标签页？未保存内容可能丢失。","DeskPilot",MessageBoxButtons.OKCancel)==DialogResult.OK)Send("close",id);
                }));
            }
            strip.ResumeLayout();
        }
        void Send(string op,string target="",string value="",bool allow=false){
            if(busy){if(op!="tabs")status.Text="请稍候，正在处理上一次操作";return;}
            busy=true;
            string data=json.Serialize(new{op,target,value,allow});
            ThreadPool.QueueUserWorkItem(delegate{
                try{
                    output.WriteLine(data);
                    var reply=json.DeserializeObject(input.ReadLine()) as System.Collections.Generic.Dictionary<string,object>;
                    BeginInvoke((Action)delegate{
                        busy=false;
                        refreshAt=clock.ElapsedMilliseconds+2000;
                        if(reply.ContainsKey("error")){
                            if(op!="tabs")status.Text=(string)reply["error"];
                            if(op=="hello"){registered=false;ready.Set();}
                            return;
                        }
                        if(op=="hello"){ready.Set();refreshAt=0;return;}
                        if(op=="tabs"){ShowTabs((object[])reply["tabs"]);return;}
                        if(reply.ContainsKey("target") && (op!="close"||target==selected))
                            selected=(string)reply["target"]??"";
                        dirty=false;fingerprint="";refreshAt=0;
                        status.Text=op=="revoke"?"已撤销 AI 应用授权":"操作已完成";
                    });
                }catch{registered=false;leave.Set();ready.Set();}
            });
        }
        void StartExe(){
            using(var dlg=new Form{Text="启动 EXE",Width=560,Height=178,StartPosition=FormStartPosition.CenterParent}){
                var path=new TextBox{Left=12,Top=36,Width=515};
                var allow=new CheckBox{Text="允许 AI 今后按名称启动此应用",Left=12,Top=77,Width=300};
                var ok=Make("启动",delegate{dlg.DialogResult=DialogResult.OK;});
                ok.Location=new Point(434,74);
                dlg.Controls.AddRange(new Control[]{new Label{Text="可信程序完整路径（默认仅本次启动）",Left=12,Top=10,Width=480},path,allow,ok});
                dlg.Font=Font;
                dlg.AutoScaleMode=AutoScaleMode.None;
                int w=Math.Min(Screen.FromControl(this).WorkingArea.Width-50,Font.Height*37);
                int unit=Font.Height+12;
                dlg.ClientSize=new Size(w,unit*4+20);
                dlg.Controls[0].SetBounds(12,8,w-24,unit);
                path.SetBounds(12,unit+8,w-24,unit);
                allow.SetBounds(12,2*unit+12,w-24,unit);
                ok.AutoSize=false;ok.SetBounds(w-4*unit-12,3*unit+10,4*unit,unit);
                if(dlg.ShowDialog(this)==DialogResult.OK)Send("exe","",path.Text,allow.Checked);
            }
        }
        void BuildTools(){
            AutoScaleMode=AutoScaleMode.None;
            using(var graphics=CreateGraphics())dpi=graphics.DpiX/96f;
            LoadSettings();SetupMenu();back.Dock=DockStyle.None;
            fold=Make("收起",delegate{Fold(!collapsed,false);});
            zoom=Make("125%",delegate{
                percent=percent>=200?100:percent+25;
                Refit();SaveSettings();
            });
            shot=Make("截图",delegate{CaptureMonitor(true);});
            fold.AutoSize=zoom.AutoSize=shot.AutoSize=false;
            new ToolTip().SetToolTip(zoom,"点击切换工具栏大小：100% 至 200%");
            status.Text="点击百分比调整大小 · 拖动标题栏移动";
            strip.WrapContents=false;strip.AutoScroll=true;
            tools.WrapContents=true;tools.AutoScroll=false;
            address.TextChanged+=delegate{if(address.Focused)dirty=true;};
            address.KeyDown+=delegate(object o,KeyEventArgs e){
                if(e.KeyCode==Keys.Enter){e.SuppressKeyPress=true;Send("go",selected,address.Text);}
            };
            tools.Controls.AddRange(new Control[]{
                Make("←",delegate{Send("back",selected);}),Make("→",delegate{Send("forward",selected);}),
                Make("↻",delegate{Send("reload",selected);}),Make("＋",delegate{Send(selected==""?"open":"new",selected);}),
                address,Make("启动浏览器",delegate{Send("open","",dirty?address.Text:"");}),
                Make("转到网址",delegate{Send("go",selected,address.Text);})
            });
            foreach(Control c in tools.Controls)if(c is Button)c.AutoSize=false;
            Controls.AddRange(new Control[]{fold,zoom,shot,status,strip,tools});
            var area=hasPosition?Screen.FromPoint(Location).WorkingArea:Screen.PrimaryScreen.WorkingArea;
            int center=hasPosition?Left:area.Left+area.Width/2;
            Fit(area);
            Left=Math.Max(area.Left,Math.Min(center-Width/2,area.Right-Width));
            if(!hasPosition)Top=area.Top;
            away=clock.ElapsedMilliseconds;
        }

        public ExitBar() {
            FormBorderStyle=FormBorderStyle.FixedToolWindow;
            TopMost=true;ShowInTaskbar=false;StartPosition=FormStartPosition.Manual;
            Location=new Point(20,16);ClientSize=new Size(340,46);
            Text="DeskPilot · 原生接管";
            back.Dock=DockStyle.Fill;back.Text="返回原桌面   Ctrl + Alt + F11";
            back.BackColor=Color.FromArgb(8,105,92);back.ForeColor=Color.White;
            back.FlatStyle=FlatStyle.Flat;
            back.Click+=delegate{leave.Set();};Controls.Add(back);BuildTools();
            timer.Interval=200;
            timer.Tick+=delegate{
                Interlocked.Exchange(ref pulse,clock.ElapsedMilliseconds);
                if(finished){timer.Stop();Close();return;}
                long end=Interlocked.Read(ref deadline);
                if(end>0){
                    Hover();
                    if(!collapsed&&!busy&&clock.ElapsedMilliseconds>=refreshAt)Send("tabs");
                    var remaining=end==long.MaxValue?long.MaxValue:Math.Max(0,(end-clock.ElapsedMilliseconds+999)/1000);
                    back.Text=remaining<=60?"返回原桌面 · "+remaining+" 秒后返回":"返回原桌面    Ctrl + Alt + F11";
                    if(remaining==0)leave.Set();
                }
            };
        }
        protected override void OnShown(EventArgs e) {
            base.OnShown(e);
            registered=RegisterHotKey(Handle,1,3,0x7A);
            Interlocked.Exchange(ref pulse,clock.ElapsedMilliseconds);
            if(!RegisterHotKey(Handle,2,3,0x41))menu.Items[0].Text="区域截图（快捷键被占用）";
            if(!RegisterHotKey(Handle,3,3,0x53))menu.Items[1].Text="整屏截图（快捷键被占用）";
            RegisterHotKey(Handle,4,3,0x20);
            timer.Start();Send("hello");
        }
        protected override void WndProc(ref Message m){
            if(m.Msg==0x312 && m.WParam.ToInt32()==1)leave.Set();
            if(m.Msg==0x312 && Enabled && shot.Enabled && CanCapture()){
                int key=m.WParam.ToInt32();
                if(key==2||key==3)CaptureMonitor(key==2);
                if(key==4)Fold(!collapsed,false);
            }
            base.WndProc(ref m);
        }
        protected override void OnFormClosing(FormClosingEventArgs e){
            leave.Set();
            if(!finished && e.CloseReason==CloseReason.UserClosing){e.Cancel=true;return;}
            for(int key=1;key<=4;key++)UnregisterHotKey(Handle,key);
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
            var input=new InputInfo{size=8};
            GetLastInputInfo(ref input);
            uint last=input.tick;
            int limit=minutes;
            Interlocked.Exchange(ref deadline,Limit(clock.ElapsedMilliseconds,limit));
            switched=SwitchDesktop(dest);
            if(!switched)return 6;
            while(!leave.WaitOne(150)){
                if((GetLastInputInfo(ref input)&&last!=input.tick)||limit!=minutes){
                    last=input.tick;limit=minutes;
                    Interlocked.Exchange(ref deadline,Limit(clock.ElapsedMilliseconds,limit));
                }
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
