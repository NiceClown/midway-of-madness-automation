using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("Midway of Madness Automation Setup")]
[assembly: AssemblyProduct("Midway of Madness Automation")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

internal sealed class Setup : Form
{
    const string Product = "Midway of Madness Automation";
    const string Identity = "MidwayOfMadnessAutomation-1.0.0";
    const string Marker = ".midway-version";
    static readonly string Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MidwayOfMadnessAutomation");
    static readonly string DesktopLink = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), Product + ".lnk");
    static readonly Color Gold = Color.FromArgb(255,204,118);
    static readonly Color Ink = Color.FromArgb(234,239,249);
    static readonly Color Night = Color.FromArgb(16,18,27);
    readonly Button primary = new Button(), secondary = new Button();
    readonly ProgressBar progress = new ProgressBar();
    readonly CheckBox desktop = new CheckBox();
    readonly Label status = new Label();
    bool busy = false;

    static string Child(string folder, string name)
    {
        string root = Path.GetFullPath(folder).TrimEnd('\\') + "\\";
        string file = Path.GetFullPath(Path.Combine(root, name.Replace('/', '\\')));
        if (name.Contains(":") || name.Contains("..") || !file.StartsWith(root, StringComparison.OrdinalIgnoreCase))
            throw new IOException("Unexpected installation path.");
        string dir = file;
        while (dir != null && dir.Length >= root.Length - 1) {
            if ((Directory.Exists(dir) || File.Exists(dir)) && (File.GetAttributes(dir) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("A link or junction blocks installation. Choose a clean app folder.");
            dir = Path.GetDirectoryName(dir);
        }
        return file;
    }

    static bool Installed(string folder)
    {
        string tag = Child(folder, Marker);
        return File.Exists(tag) && File.ReadAllText(tag) == Identity;
    }

    static ZipArchive Payload()
    {
        return new ZipArchive(Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload"), ZipArchiveMode.Read);
    }

    static void Install(string folder, Action<int> update)
    {
        if (Directory.Exists(folder) && !Installed(folder) && File.Exists(Child(folder, Marker)))
            throw new IOException("This folder contains a different release. Remove it using its original installer first.");
        if (Installed(folder)) throw new IOException("This release is already installed.");
        Directory.CreateDirectory(folder);
        var created = new List<string>();
        try {
            using (var archive = Payload()) {
                int done = 0, last = -1;
                foreach (var entry in archive.Entries) {
                    string dest = Child(folder, entry.FullName);
                    if ((entry.FullName == "app/settings.json" || entry.FullName == "app/roll.json") && File.Exists(dest))
                        continue; // Keep user edits preserved by a previous uninstall.
                    Directory.CreateDirectory(Path.GetDirectoryName(dest));
                    using (var input = entry.Open())
                    using (var output = new FileStream(dest, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                        created.Add(dest);
                        input.CopyTo(output);
                        if (output.Length != entry.Length) throw new IOException("Incomplete installation file.");
                    }
                    int percent = ++done * 100 / archive.Entries.Count;
                    if (percent != last) { update(percent); last = percent; }
                }
            }
            using (var f = new StreamWriter(new FileStream(Child(folder, Marker), FileMode.CreateNew)))
                f.Write(Identity);
        } catch {
            // Roll back only the files this invocation created.
            foreach (string file in created) { try { File.Delete(file); } catch (IOException) {} }
            throw;
        }
    }

    static void Remove(string folder, Action<int> update)
    {
        if (!Installed(folder)) throw new IOException("No matching installation was found.");
        var dirs = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        using (var archive = Payload())
        using (var hash = SHA256.Create()) {
            int done = 0, last = -1;
            foreach (var entry in archive.Entries) {
                string file = Child(folder, entry.FullName);
                if (File.Exists(file)) {
                    string expected, actual;
                    using (var s = entry.Open()) expected = Convert.ToBase64String(hash.ComputeHash(s));
                    using (var s = File.OpenRead(file)) actual = Convert.ToBase64String(hash.ComputeHash(s));
                    if (expected == actual) File.Delete(file);
                }
                string dir = Path.GetDirectoryName(file);
                while (dir != folder && dir.Length > folder.Length) { dirs.Add(dir); dir = Path.GetDirectoryName(dir); }
                int percent = ++done * 100 / archive.Entries.Count;
                if (percent != last) { update(percent); last = percent; }
            }
        }
        File.Delete(Child(folder, Marker));
        var ordered = new List<string>(dirs);
        ordered.Sort((a,b) => b.Length.CompareTo(a.Length));
        foreach (string dir in ordered)
            if (Directory.Exists(dir) && Directory.GetFileSystemEntries(dir).Length == 0) Directory.Delete(dir, false);
    }

    static string Python { get { return Child(Home, "runtime/pythonw.exe"); } }
    static string App { get { return Child(Home, "app"); } }
    static string Args { get { return "-B -X utf8 \"" + Child(Home,"app/launcher.py") + "\""; } }

    static void Shortcut(bool create)
    {
        if (!create && !File.Exists(DesktopLink)) return;
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link = shell.CreateShortcut(DesktopLink);
        if (!create) {
            if (String.Equals(link.TargetPath, Python, StringComparison.OrdinalIgnoreCase) && link.Arguments == Args)
                File.Delete(DesktopLink);
            return;
        }
        if (File.Exists(DesktopLink)) throw new IOException("A desktop shortcut already exists. It was left unchanged.");
        link.TargetPath = Python;
        link.Arguments = Args;
        link.WorkingDirectory = App;
        link.IconLocation = Child(Home, "app/assets/balagan.ico") + ",0";
        link.Description = Product;
        link.Save();
    }

    Label Copy(string text, int y, int h, float size, Color color, bool bold)
    {
        Label label = new Label {Text=text, ForeColor=color, Font=new Font("Segoe UI",size,bold ? FontStyle.Bold : FontStyle.Regular)};
        label.SetBounds(30,y,560,h);
        Controls.Add(label);
        return label;
    }

    Setup()
    {
        Text = Product + " Setup";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor = Night;
        ForeColor = Ink;
        Font = new Font("Segoe UI",10);
        AutoScaleDimensions = new SizeF(96,96);
        AutoScaleMode = AutoScaleMode.Dpi;
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        ClientSize = new Size(620,430);
        Copy("DOTA 2    /    WINDOWS x64                                    VERSION 1.0.0",24,22,9,Gold,true);
        Copy(Product,51,45,20,Ink,true);
        Copy("Russian Dota 2 client only",105,25,12,Gold,true);
        Copy("Choose English or Russian in the launcher. Screen reading requires Windows OCR for Russian and English (US). The included profiles use 2560 × 1440.",138,57,10,Ink,false);
        Copy("The app includes its own Python runtime. Setup makes no changes to Dota 2. Run this installer again to remove the app.",199,52,10,Ink,false);
        desktop.Text = "Create a desktop shortcut";
        desktop.Checked = true;
        desktop.SetBounds(32,250,480,26);
        status.SetBounds(30,285,560,45);
        status.AutoEllipsis = true;
        progress.SetBounds(32,335,556,7);
        primary.SetBounds(416,362,172,42);
        secondary.SetBounds(32,362,155,42);
        foreach (Button b in new Button[]{primary,secondary}) {
            b.FlatStyle = FlatStyle.Flat; b.FlatAppearance.BorderSize=0;
            b.Cursor = Cursors.Hand; b.Font=new Font("Segoe UI",10,FontStyle.Bold);
        }
        primary.BackColor = Gold; primary.ForeColor = Night;
        secondary.BackColor = Color.FromArgb(40,46,64);
        Controls.AddRange(new Control[]{desktop,status,progress,primary,secondary});
        primary.Click += delegate {
            if (!Installed(Home)) { Run(true); return; }
            try {
                Process.Start(new ProcessStartInfo(Python,Args) {WorkingDirectory=App,UseShellExecute=false});
                Close();
            } catch (Exception ex) { MessageBox.Show(this,ex.Message,Text); }
        };
        secondary.Click += delegate {
            if (!Installed(Home)) { Close(); return; }
            if (MessageBox.Show(this,"Close the launcher first. Remove the application and its runtime? Your local settings and calibration will be kept.",Text,MessageBoxButtons.YesNo,MessageBoxIcon.Question) == DialogResult.Yes)
                Run(false);
        };
        FormClosing += (sender,e) => { if (busy) e.Cancel=true; };
        RefreshState();
    }

    void RefreshState()
    {
        bool installed = Installed(Home);
        desktop.Visible = !installed;
        primary.Text = installed ? "Open launcher" : "Install";
        secondary.Text = installed ? "Uninstall" : "Cancel";
        status.Text = installed ? "Installed for this Windows user.\n" + Home : "Install for this Windows user in\n" + Home;
    }

    async void Run(bool install)
    {
        busy = true;
        primary.Enabled = secondary.Enabled = desktop.Enabled = false;
        status.Text = install ? "Installing application and private runtime…" : "Removing application files…";
        var report = new Action<int>(value => BeginInvoke(new Action(() => progress.Value=value)));
        try {
            if (install) {
                await Task.Run(() => Install(Home,report));
                if (desktop.Checked) Shortcut(true);
            } else {
                await Task.Run(() => Remove(Home,report));
                Shortcut(false);
            }
            RefreshState();
            if (!install) status.Text = "App removed. Local settings and changed files were kept.";
        } catch (Exception ex) {
            RefreshState();
            MessageBox.Show(this,ex.Message,Text,MessageBoxButtons.OK,MessageBoxIcon.Warning);
        } finally {
            busy = false;
            primary.Enabled = secondary.Enabled = desktop.Enabled = true;
        }
    }

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length == 1 && args[0] == "--verify") {
            // Never touch the real installation, settings, or Desktop in a build test.
            string dir = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "verification");
            try {
                if (Directory.Exists(dir)) return 3;
                Install(dir, i => {});
                if (!Installed(dir)) return 4;
                string local = Child(dir, "app/local");
                Directory.CreateDirectory(local);
                string sample = Child(dir, "app/local/verify.txt");
                File.WriteAllText(sample, Identity);
                Remove(dir, i => {});
                if (Installed(dir) || File.Exists(Child(dir,"runtime/python.exe")) ||
                        !File.Exists(sample) || File.ReadAllText(sample) != Identity) return 6;
                File.Delete(sample);
                Install(dir, i => {});
                return Installed(dir) ? 0 : 7;
            } catch (Exception ex) {
                File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"verify-error.txt"),ex.ToString());
                return 5;
            }
        }
        if (args.Length != 0) return 2;
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        try { Application.Run(new Setup()); return 0; }
        catch (Exception ex) { MessageBox.Show(ex.Message,Product); return 1; }
    }
}
