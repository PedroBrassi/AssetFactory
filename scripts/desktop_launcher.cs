using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("AssetFactory Launcher")]
[assembly: AssemblyProduct("AssetFactory")]
[assembly: AssemblyDescription("Desktop launcher for the local AssetFactory installation")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

internal static class AssetFactoryLauncher
{
    private const string ProjectRoot = @"@@PROJECT_ROOT@@";
    private const string Python = @"@@PYTHON@@";

    [STAThread]
    private static int Main(string[] args)
    {
        bool check = args.Length == 1 && args[0] == "--check";
        try
        {
            if (!Directory.Exists(ProjectRoot) || !File.Exists(Path.Combine(ProjectRoot, "ui", "main_window.py")))
                throw new InvalidOperationException("A pasta do AssetFactory foi movida ou não está disponível. Recrie o lançador pelo projeto.");
            if (!File.Exists(Python))
                throw new InvalidOperationException("O Python configurado não foi encontrado. Confira a instalação do AssetFactory.");
            ProcessStartInfo info = new ProcessStartInfo();
            info.FileName = Python;
            info.Arguments = "-B -m scripts.desktop_app" + (check ? " --check" : "");
            info.WorkingDirectory = ProjectRoot;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
            info.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            using (Process process = Process.Start(info))
            {
                if (process == null) throw new InvalidOperationException("Não foi possível abrir o aplicativo.");
                if (check)
                {
                    process.WaitForExit();
                    return process.ExitCode;
                }
            }
            return 0;
        }
        catch (Exception error)
        {
            if (!check) MessageBox.Show(error.Message, "AssetFactory", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
