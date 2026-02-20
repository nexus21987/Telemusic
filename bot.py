import os
import logging
import asyncio
import tempfile
import re
import subprocess
import time
import json
import hashlib
from datetime import datetime
from typing import Optional, List, Dict
from dataclasses import dataclass
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)
import yt_dlp
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.WARNING
)
logger = logging.getLogger(__name__)

@dataclass
class MusicTrack:
    title: str
    artist: str
    url: str
    video_id: str
    duration: int

class FastMusicBot:
    def __init__(self):
        self.telegram_token = os.getenv('TELEGRAM_BOT_TOKEN')
        
        if not self.telegram_token:
            raise ValueError("❌ TELEGRAM_BOT_TOKEN not found!")
        
        # Thread pool
        self.thread_pool = ThreadPoolExecutor(max_workers=8)
        
        # In-memory cache
        self.search_cache: Dict[str, MusicTrack] = {}
        self.audio_cache: Dict[str, str] = {}
        self.similar_cache: Dict[str, List[Dict]] = {}
        
        # User data
        self.user_favorites: Dict[int, List[str]] = defaultdict(list)
        
        # Set FFmpeg path
        self.ffmpeg_path = r'C:\Users\Administrator\Downloads\ffmpeg-master-latest-win64-gpl-shared\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe'
        
        # Use temp directory for speed
        self.download_dir = Path(tempfile.gettempdir()) / "fast_music"
        self.download_dir.mkdir(exist_ok=True)
        
        # Ultra-optimized yt-dlp options
        self.ydl_opts = {
            'format': 'bestaudio[filesize<8M]/bestaudio[filesize<15M]/bestaudio',
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '96',
            }],
            'ffmpeg_location': self.ffmpeg_path,
            'outtmpl': str(self.download_dir / '%(id)s.%(ext)s'),
            'quiet': True,
            'no_warnings': True,
            'ignoreerrors': True,
            'buffersize': 1024 * 1024,
            'http_chunk_size': 10_485_760,
            'socket_timeout': 5,
            'retries': 1,
        }

    async def search_and_download(self, query: str) -> Optional[MusicTrack]:
        """Combined search + download"""
        try:
            # Check cache
            if query in self.search_cache:
                track = self.search_cache[query]
                if track.video_id in self.audio_cache:
                    return track
            
            # Search and download in one go
            ydl_opts = {
                'format': 'bestaudio[filesize<8M]',
                'postprocessors': [{
                    'key': 'FFmpegExtractAudio',
                    'preferredcodec': 'mp3',
                    'preferredquality': '96',
                }],
                'ffmpeg_location': self.ffmpeg_path,
                'outtmpl': str(self.download_dir / '%(id)s.%(ext)s'),
                'default_search': 'ytsearch1',
                'quiet': True,
            }
            
            loop = asyncio.get_event_loop()
            
            def download_and_extract():
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    # This downloads automatically
                    info = ydl.extract_info(f"ytsearch1:{query}", download=True)
                    
                    if info and 'entries' in info and info['entries']:
                        video = info['entries'][0]
                        video_id = video['id']
                        
                        # Find downloaded file
                        mp3_path = self.download_dir / f"{video_id}.mp3"
                        if mp3_path.exists():
                            self.audio_cache[video_id] = str(mp3_path)
                            
                            # Extract artist quickly
                            title = video.get('title', 'Unknown')
                            artist = self.extract_artist_fast(title, video.get('uploader', ''))
                            
                            return MusicTrack(
                                title=title[:50],
                                artist=artist[:40],
                                url=f"https://youtube.com/watch?v={video_id}",
                                video_id=video_id,
                                duration=video.get('duration', 0)
                            )
                    return None
            
            track = await loop.run_in_executor(self.thread_pool, download_and_extract)
            
            if track:
                self.search_cache[query] = track
                return track
                
        except Exception as e:
            logger.error(f"Search error: {e}")
        return None

    def extract_artist_fast(self, title: str, uploader: str) -> str:
        """Fast artist extraction"""
        # Quick patterns
        patterns = [
            (r'^(.*?)\s*[-–:]', 1),
            (r'^(.*?)\s*\|', 1),
            (r'^(.*?)\s*\(', 1),
        ]
        
        for pattern, _ in patterns:
            match = re.search(pattern, title)
            if match:
                artist = match.group(1).strip()
                if len(artist) < 40:
                    return artist
        
        # Clean uploader
        uploader = re.sub(r'\s*[-–:|].*$', '', uploader)
        return uploader[:40]

    async def get_similar_songs_fast(self, track: MusicTrack, limit: int = 3) -> List[Dict]:
        """Get similar songs quickly"""
        # Check cache
        cache_key = f"{track.video_id}_similar"
        if cache_key in self.similar_cache:
            return self.similar_cache[cache_key]
        
        similar = []
        try:
            ydl_opts = {
                'quiet': True,
                'extract_flat': 'in_playlist',
                'default_search': 'ytsearch5',
                'ignoreerrors': True,
            }
            
            loop = asyncio.get_event_loop()
            
            def search():
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    result = ydl.extract_info(f"ytsearch5:{track.artist} songs", download=False)
                    return result
            
            result = await loop.run_in_executor(self.thread_pool, search)
            
            if result and 'entries' in result:
                count = 0
                for video in result['entries']:
                    if video and count < limit:
                        if video.get('id') != track.video_id:
                            title = video.get('title', 'Unknown')
                            artist = self.extract_artist_fast(title, video.get('uploader', ''))
                            
                            similar.append({
                                'title': title[:25],
                                'artist': artist[:20],
                                'video_id': video['id']
                            })
                            count += 1
            
            self.similar_cache[cache_key] = similar
            
        except Exception as e:
            logger.error(f"Similar songs error: {e}")
        
        return similar

    async def download_by_id(self, video_id: str) -> Optional[str]:
        """Download by video ID (for callbacks)"""
        # Check cache
        if video_id in self.audio_cache:
            return self.audio_cache[video_id]
        
        try:
            url = f"https://youtube.com/watch?v={video_id}"
            
            ydl_opts = {
                'format': 'bestaudio[filesize<8M]',
                'postprocessors': [{
                    'key': 'FFmpegExtractAudio',
                    'preferredcodec': 'mp3',
                    'preferredquality': '96',
                }],
                'ffmpeg_location': self.ffmpeg_path,
                'outtmpl': str(self.download_dir / f"{video_id}.%(ext)s"),
                'quiet': True,
            }
            
            loop = asyncio.get_event_loop()
            
            def download():
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([url])
                    mp3_path = self.download_dir / f"{video_id}.mp3"
                    if mp3_path.exists():
                        self.audio_cache[video_id] = str(mp3_path)
                        return str(mp3_path)
                    return None
            
            result = await loop.run_in_executor(self.thread_pool, download)
            return result
            
        except Exception as e:
            logger.error(f"Download error: {e}")
        return None

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Start command"""
        welcome = (
            "🚀 **HYPER-FAST MUSIC BOT**\n\n"
            "⚡ **3-5 SECOND DELIVERY** ⚡\n\n"
            "Just send me any song name!\n\n"
            "**Examples:**\n"
            "• Believer\n"
            "• Shape of You\n"
            "• Despacito\n\n"
            "**Commands:**\n"
            "/help - Show commands\n"
            "/favorites - Your favorites\n\n"
            "**Try it now!** Send a song name 👇"
        )
        
        await update.message.reply_text(welcome, parse_mode='Markdown')

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Help command"""
        help_text = (
            "🚀 **HOW TO USE** 🚀\n\n"
            "1️⃣ Send any song name\n"
            "2️⃣ Get song in 3-5 seconds\n"
            "3️⃣ Get 3 similar songs\n\n"
            "**Commands:**\n"
            "/favorites - Your favorite songs\n"
            "/speedtest - Test download speed\n\n"
            "**Tips:**\n"
            "• First download takes 5-8 sec\n"
            "• Replays are instant (cached)\n"
            "• Click ▶️ to play similar songs"
        )
        
        await update.message.reply_text(help_text, parse_mode='Markdown')

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle song searches"""
        start_time = time.time()
        query = update.message.text
        user_id = update.effective_user.id
        
        # Send typing indicator
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")
        
        # Processing message
        msg = await update.message.reply_text("⚡ **Processing...**", parse_mode='Markdown')
        
        # Search and download
        track = await self.search_and_download(query)
        
        if not track:
            await msg.edit_text("❌ Song not found! Try another name.")
            return
        
        # Send voice message
        if track.video_id in self.audio_cache:
            audio_path = self.audio_cache[track.video_id]
            await msg.edit_text(f"✅ **Cached:** {track.title[:30]}...\n⚡ Sending...", parse_mode='Markdown')
        else:
            await msg.edit_text(f"✅ **Found:** {track.title[:30]}...\n⬇️ Downloading...", parse_mode='Markdown')
            # Wait a moment for download to complete
            await asyncio.sleep(0.5)
            audio_path = self.audio_cache.get(track.video_id)
        
        if not audio_path:
            await msg.edit_text("❌ Download failed! Try again.")
            return
        
        # Send voice
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="upload_voice")
        
        with open(audio_path, 'rb') as audio:
            caption = f"⚡ {track.title[:30]}...\n⏱️ {time.time()-start_time:.1f}s"
            await update.message.reply_voice(voice=audio, caption=caption)
        
        # Get similar songs
        similar_msg = await update.message.reply_text("🔄 Finding similar songs...")
        
        similar_songs = await self.get_similar_songs_fast(track, 3)
        
        if similar_songs:
            keyboard = []
            for song in similar_songs:
                btn = InlineKeyboardButton(
                    f"▶️ {song['title'][:20]}...",
                    callback_data=f"p_{song['video_id']}"
                )
                keyboard.append([btn])
            
            # Favorite button
            fav_btn = InlineKeyboardButton(
                "❤️ Favorite",
                callback_data=f"f_{track.video_id}"
            )
            keyboard.append([fav_btn])
            
            await similar_msg.edit_text(
                "🎧 **Similar Songs:**",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        else:
            await similar_msg.edit_text("No similar songs found.")
        
        # Clean up
        await msg.delete()

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle callbacks"""
        query = update.callback_query
        await query.answer()
        
        data = query.data
        user_id = update.effective_user.id
        
        if data.startswith("p_"):  # Play song
            video_id = data[2:]
            
            # Check cache
            if video_id in self.audio_cache:
                audio_path = self.audio_cache[video_id]
                await query.edit_message_text("⚡ Sending cached song...")
                
                with open(audio_path, 'rb') as audio:
                    await context.bot.send_voice(
                        chat_id=update.effective_chat.id,
                        voice=audio,
                        caption="⚡ From cache (0 sec)"
                    )
                await query.delete_message()
                return
            
            # Download
            await query.edit_message_text("⚡ Downloading (3-5 sec)...")
            audio_path = await self.download_by_id(video_id)
            
            if audio_path:
                with open(audio_path, 'rb') as audio:
                    await context.bot.send_voice(
                        chat_id=update.effective_chat.id,
                        voice=audio
                    )
                await query.delete_message()
            else:
                await query.edit_message_text("❌ Download failed!")
        
        elif data.startswith("f_"):  # Add to favorites
            video_id = data[2:]
            fav_entry = f"fav_{video_id}"
            
            if fav_entry not in self.user_favorites[user_id]:
                self.user_favorites[user_id].append(fav_entry)
                await query.edit_message_text("✅ Added to favorites!")
            else:
                await query.edit_message_text("✅ Already in favorites!")

    async def favorites_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show favorites"""
        user_id = update.effective_user.id
        favs = self.user_favorites[user_id]
        
        if favs:
            text = "❤️ **Your Favorites:**\n\n"
            keyboard = []
            for i, fav in enumerate(favs[-5:], 1):
                video_id = fav.replace("fav_", "")
                text += f"{i}. Cached song\n"
                btn = InlineKeyboardButton(
                    f"▶️ {i}",
                    callback_data=f"p_{video_id}"
                )
                keyboard.append([btn])
            await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
        else:
            await update.message.reply_text("No favorites yet. Use ❤️ button!")

    async def speedtest_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Test download speed"""
        msg = await update.message.reply_text("⚡ Testing speed...")
        
        start = time.time()
        track = await self.search_and_download("believer imagine dragons")
        total = time.time() - start
        
        if track:
            await msg.edit_text(f"⚡ **Speed Test Result:**\n\n✅ Downloaded in {total:.1f} seconds")
        else:
            await msg.edit_text("❌ Speed test failed!")

    def run(self):
        """Start the bot"""
        app = Application.builder().token(self.telegram_token).build()
        
        # Add handlers
        app.add_handler(CommandHandler("start", self.start_command))
        app.add_handler(CommandHandler("help", self.help_command))
        app.add_handler(CommandHandler("favorites", self.favorites_command))
        app.add_handler(CommandHandler("speedtest", self.speedtest_command))
        
        # Message handler
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message))
        
        # Callback handler
        app.add_handler(CallbackQueryHandler(self.handle_callback))
        
        print("\n" + "="*50)
        print("🚀 HYPER-FAST MUSIC BOT")
        print("="*50)
        print(f"✅ Bot is running!")
        print(f"📁 Temp folder: {self.download_dir}")
        print("="*50)
        print("\nPress Ctrl+C to stop\n")
        
        app.run_polling()

if __name__ == "__main__":
    try:
        bot = FastMusicBot()
        bot.run()
    except KeyboardInterrupt:
        print("\n👋 Bot stopped")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        print(f"\n❌ Error: {e}")