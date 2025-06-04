import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, Gdk ,Pango
import os
import threading
import time
import requests
import subprocess
import re
from datetime import datetime, timedelta
import sys
import os
import difflib
import unicodedata
import subprocess
from gi.repository import Gtk



HISTORY_FILE = os.path.expanduser("~/download_history.txt")



def format_size(size_bytes):
    """Convert bytes to human-readable format (KB, MB, GB)"""
    if size_bytes == 0:
        return "0 bytes"
    
    size_names = ["bytes", "KB", "MB", "GB", "TB"]
    i = 0
    size = float(size_bytes)
    
    while size >= 1024 and i < len(size_names)-1:
        size /= 1024
        i += 1
    
    return f"{size:.2f} {size_names[i]}"

class HistoryRow(Gtk.ListBoxRow):
    def __init__(self, entry_text):
        super().__init__()
        self.entry_text = entry_text
        
        # Split the tab-separated values
        parts = entry_text.split('\t')
        if len(parts) >= 5:
            timestamp, url, filename, size, status = parts[:5]
            display_text = f"{timestamp} - {filename} - {size} - {status}"
        else:
            display_text = entry_text  # Fallback for malformed entries
        
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.add(box)
        
        label = Gtk.Label(label=display_text)
        label.set_halign(Gtk.Align.START)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        box.pack_start(label, True, True, 0)
        
        self.show_all()

class DownloadThread(threading.Thread):
    def __init__(self, url, start_byte, end_byte, filename, progress_dict, idx):
        super().__init__()
        self.url = url
        self.start_byte = start_byte
        self.end_byte = end_byte
        self.filename = filename
        self.progress_dict = progress_dict
        self.idx = idx
        self._stop_event = threading.Event()
        self.speed = 0  # KB/s
        self.last_update_time = time.time()
        self.last_bytes = 0
        self.chunk_count = 0
        self.active = False
        
    def run(self):
        custom_headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 ' +
                          '(KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36'
        }
        try:
            self.active = True
            with requests.get(self.url, headers=custom_headers, stream=True) as r:
                r.raise_for_status()
                with open(self.filename, 'r+b') as f:
                    f.seek(self.start_byte)
                    for chunk in r.iter_content(chunk_size=8192):
                        if self._stop_event.is_set():
                            return
                        if chunk:
                            f.write(chunk)
                            self.progress_dict[self.idx] += len(chunk)
                            self.chunk_count += 1
                            
                            # Calculate speed
                            now = time.time()
                            time_diff = now - self.last_update_time
                            if time_diff > 0.5:  # Update speed every 0.5 seconds
                                bytes_diff = self.progress_dict[self.idx] - self.last_bytes
                                self.speed = (bytes_diff / time_diff) / 1024  # KB/s
                                self.last_update_time = now
                                self.last_bytes = self.progress_dict[self.idx]
            self.active = False
        except Exception as e:
            print(f"Thread {self.idx} error: {e}")
            self.active = False        

    

    def stop(self):
        self._stop_event.set()

class Downloader:
    def __init__(self, url, path, threads=4):
        self.url = url
        self.path = path
        self.threads = threads
        self.threads_list = []
        self.progress = {}
        self.file_size = 0
        self.filename = ""
        self.is_youtube = "youtube.com" in url or "youtu.be" in url
        self.paused = False
        self.last_update_time = None
        self.last_downloaded = 0
        self.yt_dlp_process = None

    def get_thread_stats(self):
        stats = []
        for i, thread in enumerate(self.threads_list):
            if hasattr(thread, 'speed'):
                stats.append({
                    'id': i,
                    'progress': self.progress[i],
                    'range': f"{thread.start_byte}-{thread.end_byte}",
                    'speed': f"{thread.speed:.2f} KB/s",
                    'active': thread.active,
                    'chunks': thread.chunk_count
                })
            else:
                stats.append({
                    'id': i,
                    'progress': self.progress[i],
                    'range': "N/A",
                    'speed': "N/A",
                    'active': False,
                    'chunks': 0
                })
        return stats
        
    def log_download(self, status="completed"):
        """Log download to history file"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        size_str = format_size(self.file_size)
        log_entry = f"{timestamp}\t{self.url}\t{self.filename}\t{size_str}\t{status}\n"
        
        try:
            with open(HISTORY_FILE, "a", encoding="utf-8") as log_file:
                log_file.write(log_entry)
        except Exception as e:
            print(f"Error writing to history file: {e}")


    def get_filename_and_size(self):
        if self.is_youtube:
            try:
                result = subprocess.run(
                    ['yt-dlp', '--get-filename', '-o', '%(title)s.%(ext)s', self.url],
                    stdout=subprocess.PIPE, 
                    stderr=subprocess.PIPE,
                    text=True
                )
                if result.returncode == 0:
                    self.filename = result.stdout.strip()
                    # Get file size estimate
                    size_result = subprocess.run(
                        ['yt-dlp', '--get-filename', '-o', '%(filesize)s', self.url],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True
                    )
                    if size_result.returncode == 0 and size_result.stdout.strip().isdigit():
                        self.file_size = int(size_result.stdout.strip())
                    else:
                        self.file_size = 0  # Unknown size
                    return True
                else:
                    print(f"Error fetching video info: {result.stderr}")
                    return False
            except Exception as e:
                print(f"Exception fetching video info: {e}")
                return False
        else:
            r = requests.head(self.url, allow_redirects=True)
            self.file_size = int(r.headers.get('content-length', 0))
            if 'content-disposition' in r.headers:
                cd = r.headers['content-disposition']
                fname = re.findall('filename="(.+)"', cd)
                self.filename = fname[0] if fname else os.path.basename(self.url)
            else:
                self.filename = os.path.basename(self.url) or 'downloaded_file.html'

            if self.file_size == 0:
                try:
                    r = requests.get(self.url, stream=True)
                    r.raise_for_status()
                    self.file_size = int(r.headers.get('content-length', 0))
                    if self.file_size == 0:
                        content = r.content
                        self.file_size = len(content)
                        file_path = os.path.join(self.path, self.filename)
                        with open(file_path, 'wb') as f:
                            f.write(content)
                        return False
                except Exception as e:
                    print(f"Could not determine file size: {e}")
                    return False
        return True

    def start_http_download(self, update_callback, finished_callback):
        file_path = os.path.join(self.path, self.filename)
        with open(file_path, 'wb') as f:
            f.truncate(self.file_size)

        part = self.file_size // self.threads
        self.progress = {i: 0 for i in range(self.threads)}

        self.threads_list = []
        for i in range(self.threads):
            start_byte = part * i
            end_byte = start_byte + part - 1 if i != self.threads - 1 else self.file_size - 1
            t = DownloadThread(self.url, start_byte, end_byte, file_path, self.progress, i)
            self.threads_list.append(t)
            t.start()

        def monitor():
            if self.paused:
                return False  # stop monitor if paused

            current_time = time.time()
            downloaded = sum(self.progress.values())
            progress_percent = downloaded / self.file_size if self.file_size > 0 else 0
            
            # Calculate download speed and ETA
            speed = 0
            eta = 0
            if self.last_update_time is not None:
                time_diff = current_time - self.last_update_time
                if time_diff > 0:
                    downloaded_diff = downloaded - self.last_downloaded
                    speed = (downloaded_diff / time_diff) / 1024  # KB/s
                    if speed > 0 and self.file_size > 0:
                        remaining = self.file_size - downloaded
                        eta = remaining / (speed * 1024)  # seconds
            
            self.last_update_time = current_time
            self.last_downloaded = downloaded
            
            update_callback(downloaded, self.file_size, progress_percent, speed, eta)

            if all(not t.is_alive() for t in self.threads_list):
                self.log_download("completed")
                finished_callback()
                return False


            return True

        GLib.timeout_add(500, monitor)  # update every 0.5 sec for smoother updates

    def start_youtube_download(self, update_callback, finished_callback):
        output_path = os.path.join(self.path, '%(title)s.%(ext)s')
        
        def run_yt_dlp():
            try:
                self.yt_dlp_process = subprocess.Popen(
                    ['yt-dlp', '-f', 'best', '-o', output_path, '--newline', self.url],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    universal_newlines=True
                )
                
                # Regex to parse yt-dlp progress output
                progress_regex = re.compile(
                    r'\[download\]\s+(?P<percent>\d+\.\d+)%\s+of\s+~?(?P<size>\d+\.?\d*)(?P<unit>[KMGT]?i?B)\s+at\s+(?P<speed>\d+\.?\d*)(?P<speedunit>[KMGT]?i?B/s)\s+ETA\s+(?P<eta>\d+:\d+)'
                )
                
                while True:
                    line = self.yt_dlp_process.stdout.readline()
                    if not line:
                        break
                    
                    # Update UI with progress
                    match = progress_regex.search(line)
                    if match:
                        percent = float(match.group('percent'))
                        size = float(match.group('size'))
                        unit = match.group('unit')
                        speed = float(match.group('speed'))
                        speedunit = match.group('speedunit')
                        eta = match.group('eta')
                        
                        # Convert size to bytes
                        size_bytes = size
                        if 'KiB' in unit:
                            size_bytes *= 1024
                        elif 'MiB' in unit:
                            size_bytes *= 1024 * 1024
                        elif 'GiB' in unit:
                            size_bytes *= 1024 * 1024 * 1024
                        
                        # Convert speed to KB/s
                        speed_kb = speed
                        if 'KiB' in speedunit:
                            speed_kb = speed
                        elif 'MiB' in speedunit:
                            speed_kb = speed * 1024
                        elif 'GiB' in speedunit:
                            speed_kb = speed * 1024 * 1024
                        
                        # Convert ETA to seconds
                        eta_parts = list(map(int, eta.split(':')))
                        if len(eta_parts) == 2:  # MM:SS
                            eta_seconds = eta_parts[0] * 60 + eta_parts[1]
                        elif len(eta_parts) == 3:  # HH:MM:SS
                            eta_seconds = eta_parts[0] * 3600 + eta_parts[1] * 60 + eta_parts[2]
                        else:
                            eta_seconds = 0
                        
                        downloaded = (percent / 100) * size_bytes
                        GLib.idle_add(
                            update_callback,
                            downloaded,
                            size_bytes,
                            percent / 100,
                            speed_kb,
                            eta_seconds
                        )
                
                self.yt_dlp_process.wait()
                if self.yt_dlp_process.returncode == 0:
                    self.log_download("completed")
                    GLib.idle_add(finished_callback)
                else:
                    self.log_download("completed")
                    GLib.idle_add(lambda: update_callback(0, 0, 0, 0, 0))
                    GLib.idle_add(lambda: self.label_status.set_text("YouTube download failed"))
            
            except Exception as e:
                print(f"Error during YouTube download: {e}")
                GLib.idle_add(lambda: update_callback(0, 0, 0, 0, 0))
                GLib.idle_add(lambda: self.label_status.set_text(f"YouTube download error: {str(e)}"))
        
        threading.Thread(target=run_yt_dlp, daemon=True).start()

    def pause(self):
        self.paused = True
        if self.is_youtube and self.yt_dlp_process:
            self.yt_dlp_process.terminate()
        for t in self.threads_list:
            t.stop()
        for t in self.threads_list:
            t.join()

    def start(self, update_callback, finished_callback):
        if not self.get_filename_and_size():
            return False
        if self.is_youtube:
            self.start_youtube_download(update_callback, finished_callback)
            return True
        else:
            self.paused = False
            self.start_http_download(update_callback, finished_callback)
            return True

class DownloadSimulator:
    def __init__(self):
        self.builder = Gtk.Builder()
        self.builder.add_from_file("UUMMEED.glade")

        self.window = self.builder.get_object("main_window")
        self.window.connect("destroy", Gtk.main_quit)
        
        css_provider = Gtk.CssProvider()
        css_provider.load_from_path("style.css")
        screen = Gdk.Screen.get_default()
        Gtk.StyleContext.add_provider_for_screen(screen, css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.entry_url = self.builder.get_object("entry_url")
        self.spin_thread_num = self.builder.get_object("spin_thread_num")
        self.spin_thread_num.set_range(1, 16)
        self.spin_thread_num.set_increments(1, 1)
        self.filechooser_root = self.builder.get_object("filechooser_root")
        self.start_button = self.builder.get_object("start_button")
        self.multi_switch = self.builder.get_object("multi_switch")

        self.label_url = self.builder.get_object("label_url")
        self.label_status = self.builder.get_object("label_status")
        self.label_size = self.builder.get_object("label_size")
        self.label_download = self.builder.get_object("label_download")
        self.label_rate = self.builder.get_object("label_rate")
        self.label_time = self.builder.get_object("label_time")
        self.label_resume = self.builder.get_object("label_resume")
        self.progress_bar = self.builder.get_object("progress_bar")
        self.pause_button = self.builder.get_object("pause_button")
        self.close_button = self.builder.get_object("close_button")
        self.log_tree_view = self.builder.get_object("log_tree_view")
        
        self.history_list = self.builder.get_object("history_list")
        self.clear_history_btn = self.builder.get_object("clear_history_btn")

        self.pause_button.connect("clicked", self.on_pause_clicked)
        self.close_button.connect("clicked", Gtk.main_quit)
        self.start_button.connect("clicked", self.on_start_clicked)
        self.clear_history_btn.connect("clicked", self.on_clear_history)
        self.history_list.connect("row-activated", self.on_history_row_activated)
        self.setup_thread_stats_view()


        self.downloader = None
        self.downloading = False

        self.load_history()

        self.window.show_all()
        
     
     
    def setup_thread_stats_view(self):
        # Create a ListStore model with columns:
        # ID, Progress, Range, Speed, Active, Chunks
        self.thread_stats_model = Gtk.ListStore(int, str, str, str, bool, int)
        self.log_tree_view.set_model(self.thread_stats_model)
        
        # Create columns
        renderer = Gtk.CellRendererText()
        
        columns = [
            ("ID", 0),
            ("Progress", 1),
            ("Byte Range", 2),
            ("Speed", 3),
            ("Active", 4),
            ("Chunks", 5)
        ]
        
        for i, (title, col_id) in enumerate(columns):
            column = Gtk.TreeViewColumn(title, renderer, text=col_id)
            if col_id == 4:  # Active column - use different renderer
                toggle_renderer = Gtk.CellRendererToggle()
                column = Gtk.TreeViewColumn(title, toggle_renderer, active=col_id)
            self.log_tree_view.append_column(column)
    
    def update_thread_stats(self):
        if self.downloader and hasattr(self.downloader, 'get_thread_stats'):
            stats = self.downloader.get_thread_stats()
            self.thread_stats_model.clear()
            
            for stat in stats:
                progress_str = f"{stat['progress']} bytes ({stat['progress']/(self.downloader.file_size)*100:.1f}%)" \
                    if self.downloader.file_size > 0 else f"{stat['progress']} bytes"
                
                self.thread_stats_model.append([
                    stat['id'],
                    progress_str,
                    stat['range'],
                    stat['speed'],
                    stat['active'],
                    stat['chunks']
                ])    
        
    def load_history(self):
        """Load history from text file and populate the list"""
        # Clear current history list
        for child in self.history_list.get_children():
            self.history_list.remove(child)
        
        # Read history file if it exists
        if os.path.exists(HISTORY_FILE):
            try:
                with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                    # Read lines in reverse order (newest first)
                    lines = f.readlines()
                    for line in reversed(lines):
                        if line.strip():  # Skip empty lines
                            row = HistoryRow(line.strip())  # Removed extra argument
                            self.history_list.add(row)
                
                self.history_list.show_all()
            except Exception as e:
                print(f"Error loading history: {e}")
                
                
    import os
    import unicodedata
    import difflib

    def find_closest_filename(self,folder, target_filename):
        target = unicodedata.normalize('NFC', target_filename)
        files = os.listdir(folder)
        files_norm = [unicodedata.normalize('NFC', f) for f in files]
        closest = difflib.get_close_matches(target, files_norm, n=1)
        if closest:
            index = files_norm.index(closest[0])
            return files[index]
        return None
                
                
    def on_history_row_activated(self,listbox,row):
        if isinstance(row, HistoryRow):
            parts = row.entry_text.split('\t')
            if len(parts) >= 5:
                timestamp, url, filename, size, status = parts[:5]
                root_path = self.filechooser_root.get_filename() or os.path.expanduser('~/Downloads')

            # Find closest matching filename on disk
                real_filename = self.find_closest_filename(root_path, filename)
                if real_filename:
                    full_path = os.path.join(root_path, real_filename)

                # Open file using xdg-open
                    import subprocess
                    try:
                        subprocess.Popen(['xdg-open', full_path])
                    except Exception as e:
                        print(f"Error opening file: {e}")
                else:
                    print(f"File not found in {root_path}: {filename}")
                    dialog = Gtk.MessageDialog(
                        transient_for=self.window,
                        flags=0,
                        message_type=Gtk.MessageType.INFO,
                        buttons=Gtk.ButtonsType.OK,
                        text="History Entry Selected"
                    )
                    dialog.format_secondary_text(
                        f"URL: {url}\nFilename: {filename}\nSize: {size}\nStatus: {status}\nTimestamp: {timestamp}"
                    )
                    dialog.run()
                    dialog.destroy()

            


            
        
                
                
                
                

    def on_delete_history_item(self, row):
        """Delete a specific history entry"""
        # Read all lines
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                lines = f.readlines()
            
            # Remove the line matching this row's text
            new_lines = [line for line in lines if line.strip() != row.entry_text]
            
            # Write back to file
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                f.writelines(new_lines)
            
            # Refresh the display
            self.load_history()
        except Exception as e:
            print(f"Error deleting history item: {e}")

    def on_clear_history(self, button):
        """Clear all history entries"""
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            flags=0,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text="Clear Download History"
        )
        dialog.format_secondary_text("Are you sure you want to clear all download history?")
        response = dialog.run()
        dialog.destroy()
        
        if response == Gtk.ResponseType.YES:
            try:
                # Clear the file
                with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                    f.write("")
                # Refresh the display
                self.load_history()
            except Exception as e:
                print(f"Error clearing history: {e}")    

    def on_start_clicked(self, button):
        notebook = self.builder.get_object("stk_2")
        notebook.set_visible_child_name("status")

        if self.downloading:
            self.label_status.set_text("Download already in progress...")
            return

        url = self.entry_url.get_text().strip()
        path = self.filechooser_root.get_filename()
        threads = self.spin_thread_num.get_value_as_int()

        if not url:
            self.label_status.set_text("Please enter a download URL.")
            return
        if not path or not os.path.isdir(path):
            self.label_status.set_text("Please select a valid download location.")
            return
        if threads < 1 or threads > 16:
            self.label_status.set_text("Threads must be between 1 and 16.")
            return

        self.label_url.set_text(f"URL: {url}")
        self.label_status.set_text("Starting download...")
        self.progress_bar.set_fraction(0.0)
        self.label_download.set_text("Downloaded: 0 bytes")
        self.label_size.set_text("Size: Unknown")
        self.label_rate.set_text("Speed: 0 KB/s")
        self.label_time.set_text("ETA: --")
        self.label_resume.set_text("Resume: Unknown")

        self.downloader = Downloader(url, path, threads)

        def update_ui(downloaded, total_size, progress_percent, speed, eta):
            self._update_progress_ui(downloaded, total_size, progress_percent, speed, eta)

        def download_finished():
            self._download_finished_ui()

        def start_download():
            started = self.downloader.start(update_ui, download_finished)
            if started:
                GLib.idle_add(self._set_downloading_flag, True)
                GLib.idle_add(lambda: self.label_status.set_text("Downloading..."))
                if self.downloader.file_size > 0:
                    GLib.idle_add(lambda: self.label_size.set_text(f"Size: {self.downloader.file_size} bytes"))
                GLib.idle_add(lambda: self.label_resume.set_text("Resume: Supported" if not self.downloader.is_youtube else "Resume: Not supported"))
            else:
                GLib.idle_add(lambda: self.label_status.set_text("Failed to start download."))

        threading.Thread(target=start_download, daemon=True).start()

    def _set_downloading_flag(self, state):
        self.downloading = state

    def _update_progress_ui(self, downloaded, total_size, progress_percent, speed, eta):
        self.progress_bar.set_fraction(progress_percent)
        
        # Format sizes for display
        downloaded_str = format_size(downloaded)
        total_size_str = format_size(total_size)
        self.label_download.set_text(f"Downloaded: {downloaded_str} / {total_size_str} ({progress_percent:.1%})")
        self.label_size.set_text(f"Size: {total_size_str}")
        
        # Format speed
        speed_str = format_size(speed * 1024) if speed > 0 else "0 bytes"
        self.label_rate.set_text(f"Speed: {speed_str}/s")
        
        # Format ETA as HH:MM:SS
        if eta > 0:
            eta_str = str(timedelta(seconds=int(eta)))
            self.label_time.set_text(f"ETA: {eta_str}")
        else:
            self.label_time.set_text("ETA: Calculating...")
        
        # Update thread stats
        self.update_thread_stats()


    def _download_finished_ui(self):
        self.label_status.set_text("Download Complete!")
        self.label_rate.set_text("Speed: 0 KB/s")
        self.label_time.set_text("ETA: Completed")
        self.downloading = False
        self.progress_bar.set_fraction(1.0)
        self.load_history()

    def on_pause_clicked(self, button):
        if self.downloader and self.downloading:
            self.downloader.pause()
            self.label_status.set_text("Download Paused.")
            self.label_rate.set_text("Speed: 0 KB/s (Paused)")
            self.downloading = False
        else:
            self.label_status.set_text("No active download to pause.")

if __name__ == "__main__":

    if not os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                f.write("")
        except Exception as e:
            print(f"Error creating history file: {e}")
    DownloadSimulator()
    Gtk.main()
