using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

internal static class StageWorker
{
    private const int MaxCapturedCharacters = 1048576;

    [STAThread]
    private static int Main()
    {
        string runtimeDirectory = AppDomain.CurrentDomain.BaseDirectory;
        string packagedPython = Path.GetFullPath(Path.Combine(runtimeDirectory, "..", "python", "python.exe"));
        string pythonPath = packagedPython;
        // ZBrush MemSaveToFile demonstrably writes .txt but did not create .json
        // in the live IPC smoke. The contents remain one UTF-8 JSON object.
        string requestPath = Path.Combine(runtimeDirectory, "request.txt");
        string legacyRequestPath = Path.Combine(runtimeDirectory, "request.json");
        string responsePath = Path.Combine(runtimeDirectory, "response.json");
        string binaryPath = Path.Combine(runtimeDirectory, "response.bin");
        string ipcPath = Path.Combine(runtimeDirectory, "response.ipc");
        string errorPath = Path.Combine(runtimeDirectory, "launcher_error.txt");
        string enginePath = Path.GetFullPath(Path.Combine(runtimeDirectory, "..", "stage_engine.py"));
        string stdoutPath = Path.Combine(runtimeDirectory, "launcher_stdout.txt");
        string stderrPath = Path.Combine(runtimeDirectory, "launcher_stderr.txt");

        // One fixed-file IPC request can run at a time. A second launch exits
        // without touching the first launch's response or logs.
        using (Mutex mutex = new Mutex(false, MutexName(runtimeDirectory)))
        {
            bool ownsMutex = false;
            string requestId = "";
            try
            {
                try { ownsMutex = mutex.WaitOne(0, false); }
                catch (AbandonedMutexException) { ownsMutex = true; }
                if (!ownsMutex) return 3;

                // Prefer the ZScript transport whenever both files exist.
                // Legacy JSON callers remain supported when request.txt is absent.
                if (!File.Exists(requestPath) && File.Exists(legacyRequestPath))
                    requestPath = legacyRequestPath;

                // The binary marker must never describe an earlier request.
                foreach (string old in new string[] { responsePath, binaryPath, ipcPath, errorPath })
                    if (File.Exists(old)) File.Delete(old);

                if (!File.Exists(pythonPath)) throw new FileNotFoundException("Bundled Python runtime was not found.", pythonPath);
                File.WriteAllText(Path.Combine(runtimeDirectory, "launcher_python.txt"), pythonPath + Environment.NewLine, new UTF8Encoding(false));
                if (!File.Exists(enginePath)) throw new FileNotFoundException("Stage engine was not found.", enginePath);
                if (!File.Exists(requestPath)) throw new FileNotFoundException("Stage request was not found.", requestPath);

                // Read and validate the request before starting the engine.
                string requestJson = File.ReadAllText(requestPath, Encoding.UTF8);
                JavaScriptSerializer serializer = new JavaScriptSerializer();
                serializer.MaxJsonLength = MaxCapturedCharacters;
                Dictionary<string, object> request = serializer.DeserializeObject(requestJson) as Dictionary<string, object>;
                if (request == null)
                    throw new InvalidDataException(Path.GetFileName(requestPath) + " must contain one JSON object.");
                object requestIdValue;
                if (request.TryGetValue("request_id", out requestIdValue)) requestId = Convert.ToString(requestIdValue);

                StringBuilder stdout = new StringBuilder();
                StringBuilder stderr = new StringBuilder();
                object outputLock = new object();
                ProcessStartInfo startInfo = new ProcessStartInfo();
                startInfo.FileName = pythonPath;
                startInfo.Arguments = QuoteArgument(enginePath) + " --request " + QuoteArgument(requestPath)
                    + " --response " + QuoteArgument(responsePath);
                startInfo.WorkingDirectory = Path.GetDirectoryName(enginePath);
                startInfo.UseShellExecute = false;
                startInfo.CreateNoWindow = true;
                startInfo.WindowStyle = ProcessWindowStyle.Hidden;
                startInfo.RedirectStandardOutput = true;
                startInfo.RedirectStandardError = true;
                startInfo.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                startInfo.EnvironmentVariables["PYTHONUTF8"] = "1";
                using (Process process = new Process())
                {
                    process.StartInfo = startInfo;
                    process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e)
                    { if (e.Data != null) lock (outputLock) AppendLimited(stdout, e.Data); };
                    process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e)
                    { if (e.Data != null) lock (outputLock) AppendLimited(stderr, e.Data); };
                    if (!process.Start()) throw new InvalidOperationException("Python process could not be started.");
                    process.BeginOutputReadLine();
                    process.BeginErrorReadLine();
                    if (!process.WaitForExit(120000))
                    {
                        process.Kill();
                        process.WaitForExit();
                        throw new TimeoutException("Stage engine exceeded the 120 second limit; inspect pending state before retrying.");
                    }
                    process.WaitForExit();
                    // Parameterless WaitForExit also waits for asynchronous
                    // stdout/stderr event handlers to drain on .NET Framework.
                    File.WriteAllText(stdoutPath, stdout.ToString(), new UTF8Encoding(false));
                    File.WriteAllText(stderrPath, stderr.ToString(), new UTF8Encoding(false));
                }
                if (!File.Exists(responsePath))
                    throw new InvalidDataException("Stage engine exited without producing response.json.");
                string responseJson = File.ReadAllText(responsePath, Encoding.UTF8);
                Dictionary<string, object> response = serializer.DeserializeObject(responseJson) as Dictionary<string, object>;
                if (response == null)
                    throw new InvalidDataException("Stage engine response.json is not a JSON object.");
                object responseIdValue;
                if (!response.TryGetValue("request_id", out responseIdValue) || Convert.ToString(responseIdValue) != requestId)
                    throw new InvalidDataException("Stage engine response request_id mismatch.");
                if (!File.Exists(binaryPath) || new FileInfo(binaryPath).Length != 16
                    || !File.Exists(ipcPath) || new FileInfo(ipcPath).Length != 1024)
                    throw new InvalidDataException("Stage engine response markers are missing or malformed.");
                // A valid engine error is an intentional response, not a launcher
                // failure. Preserve its details, request id and negative marker.
                object okValue;
                return response.TryGetValue("ok", out okValue) && okValue is bool && (bool)okValue ? 0 : 1;
            }
            catch (Exception exception)
            {
                try
                {
                    File.WriteAllText(errorPath, DateTime.UtcNow.ToString("o") + Environment.NewLine + exception.ToString(), new UTF8Encoding(false));
                    JavaScriptSerializer serializer = new JavaScriptSerializer();
                    Dictionary<string, object> failure = new Dictionary<string, object>();
                    failure["ok"] = false;
                    failure["status"] = -5;
                    failure["source"] = "StageWorker";
                    failure["request_id"] = requestId;
                    failure["error"] = exception.Message;
                    failure["launcher_error"] = "launcher_error.txt";
                    AtomicWrite(responsePath, new UTF8Encoding(false).GetBytes(serializer.Serialize(failure) + "\n"));
                    byte[] ipc = new byte[1024];
                    WriteSlot(ipc, 0, requestId);
                    WriteSlot(ipc, 512, exception.Message);
                    AtomicWrite(ipcPath, ipc);
                    byte[] marker = new byte[16];
                    Buffer.BlockCopy(BitConverter.GetBytes(-5f), 0, marker, 0, 4);
                    Buffer.BlockCopy(BitConverter.GetBytes(1f), 0, marker, 12, 4);
                    AtomicWrite(binaryPath, marker);
                }
                catch { /* WinExe must not show an unhandled-exception dialog. */ }
                return 1;
            }
            finally
            {
                if (ownsMutex) mutex.ReleaseMutex();
            }
        }
    }

    private static void AtomicWrite(string path, byte[] data)
    {
        string temporary = path + ".launcher." + Guid.NewGuid().ToString("N") + ".tmp";
        File.WriteAllBytes(temporary, data);
        if (File.Exists(path)) File.Replace(temporary, path, null);
        else File.Move(temporary, path);
    }

    private static void WriteSlot(byte[] buffer, int offset, string value)
    {
        string text = (value ?? "").Replace('\0', ' ');
        while (Encoding.UTF8.GetByteCount(text) > 255) text = text.Substring(0, text.Length - 1);
        byte[] bytes = Encoding.UTF8.GetBytes(text);
        Buffer.BlockCopy(bytes, 0, buffer, offset, bytes.Length);
    }

    private static void AppendLimited(StringBuilder buffer, string line)
    {
        int available = MaxCapturedCharacters - buffer.Length;
        if (available <= 0) return;
        buffer.Append(line, 0, Math.Min(line.Length, available));
        if (buffer.Length < MaxCapturedCharacters) buffer.AppendLine();
    }

    private static string MutexName(string runtimeDirectory)
    {
        using (SHA256 sha = SHA256.Create())
        {
            byte[] hash = sha.ComputeHash(Encoding.UTF8.GetBytes(Path.GetFullPath(runtimeDirectory).ToUpperInvariant()));
            return @"Local\CodexStageWorker_" + BitConverter.ToString(hash).Replace("-", "").Substring(0, 24);
        }
    }

    // Correct Windows argv quoting; no command interpreter is involved.
    private static string QuoteArgument(string value)
    {
        StringBuilder quoted = new StringBuilder("\"");
        int backslashes = 0;
        foreach (char character in value)
        {
            if (character == '\\') { backslashes++; continue; }
            if (character == '"')
            {
                quoted.Append('\\', backslashes * 2 + 1);
                quoted.Append('"');
            }
            else
            {
                quoted.Append('\\', backslashes);
                quoted.Append(character);
            }
            backslashes = 0;
        }
        quoted.Append('\\', backslashes * 2);
        quoted.Append('"');
        return quoted.ToString();
    }
}
