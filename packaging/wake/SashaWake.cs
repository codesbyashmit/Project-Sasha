using System;
using System.Linq;
using System.Speech.Recognition;
using System.Threading;

internal static class SashaWake
{
    private const float MinimumConfidence = 0.68f;

    private static void Emit(string message)
    {
        Console.WriteLine(message);
        Console.Out.Flush();
    }

    private static void Signal(EventWaitHandle done)
    {
        try { done.Set(); }
        catch (ObjectDisposedException) { }
    }

    private static RecognizerInfo EnglishRecognizer()
    {
        var installed = SpeechRecognitionEngine.InstalledRecognizers();
        return installed.FirstOrDefault(info => info.Culture.Name == "en-US")
            ?? installed.FirstOrDefault(info => info.Culture.TwoLetterISOLanguageName == "en");
    }

    private static bool IsWake(RecognitionResult result, string phrase)
    {
        return result != null && result.Confidence >= MinimumConfidence
            && String.Equals(result.Text, phrase, StringComparison.OrdinalIgnoreCase);
    }

    private static bool Listen(SpeechRecognitionEngine recognizer, string phrase)
    {
        using (var done = new EventWaitHandle(false, EventResetMode.ManualReset))
        {
            bool matched = false;
            recognizer.SpeechRecognized += delegate(object sender, SpeechRecognizedEventArgs args)
            {
                if (IsWake(args.Result, phrase))
                {
                    matched = true;
                    Emit("DETECTED");
                    Signal(done);
                }
            };
            recognizer.RecognizeCompleted += delegate(object sender, RecognizeCompletedEventArgs args)
            {
                if (args.Error != null && !matched)
                    Emit("ERROR recognition");
                Signal(done);
            };
            recognizer.SetInputToDefaultAudioDevice();
            recognizer.RecognizeAsync(RecognizeMode.Multiple);
            Emit("READY");

            // The application owns stdin. An EOF also stops a leftover listener.
            var watchParent = new Thread(delegate()
            {
                try { while (Console.Read() != -1) { } }
                catch (System.IO.IOException) { }
                Signal(done);
            });
            watchParent.IsBackground = true;
            watchParent.Start();

            done.WaitOne();
            recognizer.RecognizeAsyncCancel();
            return matched;
        }
    }

    public static int Main(string[] args)
    {
        RecognizerInfo info = EnglishRecognizer();
        if (info == null)
        {
            Emit("ERROR speech-language");
            return 3;
        }
        if (args.Length == 1 && args[0] == "--probe")
        {
            Emit("READY " + info.Culture.Name);
            return 0;
        }
        bool fileMode = args.Length == 3 && args[0] == "--file";
        if (!fileMode && !(args.Length == 2 && args[0] == "--listen"))
            return 2;

        try
        {
            string phrase = args[1].Trim();
            using (var recognizer = new SpeechRecognitionEngine(info))
            {
                var builder = new GrammarBuilder();
                builder.Culture = info.Culture;
                builder.Append(phrase);
                recognizer.LoadGrammar(new Grammar(builder));

                if (fileMode)
                {
                    recognizer.SetInputToWaveFile(args[2]);
                    var result = recognizer.Recognize(TimeSpan.FromSeconds(10));
                    if (!IsWake(result, phrase))
                        return 1;
                    Emit("DETECTED");
                    return 0;
                }

                return Listen(recognizer, phrase) ? 0 : 1;
            }
        }
        catch (InvalidOperationException)
        {
            Emit("ERROR microphone");
            return 4;
        }
        catch (System.Runtime.InteropServices.COMException)
        {
            Emit("ERROR microphone");
            return 4;
        }
        catch (Exception)
        {
            Emit("ERROR recognition");
            return 5;
        }
    }
}
