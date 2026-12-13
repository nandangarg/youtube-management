import yt_dlp
import argparse
import os

def download_audio(url, output_dir="."):
    """
    Downloads the audio from a YouTube video and converts it to MP3.
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    def get_opts(use_cookies=False):
        opts = {
            'format': 'bestaudio/best',
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }],
            'outtmpl': os.path.join(output_dir, '%(title)s.%(ext)s'),
            'quiet': False,
            'no_warnings': False,
        }
        if use_cookies:
            opts['cookiesfrombrowser'] = ('chrome',)
        return opts

    try:
        with yt_dlp.YoutubeDL(get_opts(use_cookies=False)) as ydl:
            print(f"Downloading audio from: {url}")
            ydl.download([url])
        print("\nDownload completed successfully!")
    except Exception as e:
        print(f"\nStandard download attempt failed: {e}")
        print("Retrying with Chrome browser cookies fallback...")
        try:
            with yt_dlp.YoutubeDL(get_opts(use_cookies=True)) as ydl:
                ydl.download([url])
            print("\nDownload completed successfully with browser cookies!")
        except Exception as e2:
            print(f"\nAn error occurred: {e2}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download audio from a YouTube video as MP3.")
    parser.add_argument("url", help="URL of the YouTube video")
    parser.add_argument("-o", "--output", default="downloads", help="Directory to save the downloaded audio (default: 'downloads')")

    args = parser.parse_args()
    
    download_audio(args.url, args.output)
