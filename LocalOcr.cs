using System;
using System.IO;
using System.Linq;
using Windows.Media.Ocr;
using Windows.Graphics.Imaging;
using Windows.Storage;
using Windows.Foundation;

class LocalOcr {
    static T Wait<T>(IAsyncOperation<T> job) {
        while (job.Status == AsyncStatus.Started) System.Threading.Thread.Sleep(10);
        return job.GetResults();
    }
    static void Main(string[] args) {
        var lang = OcrEngine.AvailableRecognizerLanguages.First(l => l.LanguageTag.StartsWith("zh"));
        var engine = OcrEngine.TryCreateFromLanguage(lang);
        foreach (string path in Directory.GetFiles(args[0], "*.png")) {
            var file = Wait(StorageFile.GetFileFromPathAsync(Path.GetFullPath(path)));
            using (var stream = Wait(file.OpenReadAsync())) {
                var decoder = Wait(BitmapDecoder.CreateAsync(stream));
                using (var bmp = Wait(decoder.GetSoftwareBitmapAsync()))
                    File.WriteAllText(path + ".txt", Wait(engine.RecognizeAsync(bmp)).Text);
            }
        }
    }
}
