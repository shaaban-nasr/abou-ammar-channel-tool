using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class Program {
    [STAThread]
    static void Main() {
        string dir = AppDomain.CurrentDomain.BaseDirectory;
        string script = Path.Combine(dir, "AbouAmmar_Tool.ps1");
        if (!File.Exists(script)) {
            MessageBox.Show("Script not found:\n" + script, "Abou Ammar Tool", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        var psi = new ProcessStartInfo {
            FileName = "powershell.exe",
            Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -STA -File \"" + script + "\"",
            WorkingDirectory = dir,
            UseShellExecute = false,
            CreateNoWindow = true,
            WindowStyle = ProcessWindowStyle.Hidden
        };
        try {
            Process.Start(psi);
        } catch (Exception ex) {
            MessageBox.Show(ex.Message, "Abou Ammar Tool", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
