using System.Windows.Forms;
class Test { [System.STAThread] static void Main(){
var f=new Form {Text="DeskPilot Test",Width=500,Height=300,StartPosition=FormStartPosition.Manual,Left=20,Top=20};
var t=new TextBox {Dock=DockStyle.Fill,Multiline=true};
t.TextChanged+=(a,b)=>f.Text="Result "+t.Text;f.Controls.Add(t);Application.Run(f);}}
