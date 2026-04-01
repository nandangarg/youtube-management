import yt_dlp
import argparse
import os

def download_audio(url, output_dir="."):
    """
    Downloads the audio from a YouTube video and converts it to MP3.
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    ydl_opts = {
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

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            print(f"Downloading audio from: {url}")
            ydl.download([url])
        print("\nDownload completed successfully!")
    except Exception as e:
        print(f"An error occurred: {e}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download audio from a YouTube video as MP3.")
    parser.add_argument("url", help="URL of the YouTube video")
    parser.add_argument("-o", "--output", default="downloads", help="Directory to save the downloaded audio (default: 'downloads')")

    args = parser.parse_args()
    
    download_audio(args.url, args.output)
