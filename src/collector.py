from dotenv import load_dotenv
import os
from twitchio.ext import commands
from utils import append_to_csv, get_current_date, log_message
from datetime import timezone, timedelta

load_dotenv()

OUTPUT_DIR = './output'

def is_question(message: str) -> bool:
    # Check for question marks
    if '?' in message or '？' in message:
        return True

    # Check for question words at the beginning
    message_lower = message.lower().strip()
    question_words = ['what', 'where', 'which']

    for word in question_words:
        if message_lower.startswith(word + ' ') or message_lower == word:
            return True

    return False

class Bot(commands.Bot):
    def __init__(self):
        super().__init__(
            token=os.getenv('OAUTH_TOKEN'),
            prefix='!',
            initial_channels=[os.getenv('CHANNEL_NAME')]
        )

    async def event_ready(self):
        log_message(f"Logged in as {self.nick}")

    async def event_message(self, message):
        if message.echo:
            return

        if is_question(message.content):
            date = get_current_date()
            file_path = os.path.join(OUTPUT_DIR, f'{date}.csv')

            # Add header if the file does not exist
            if not os.path.exists(file_path):
                append_to_csv(file_path, ["Timestamp", "User", "Message"])

            # Format timestamp inline
            jst = timezone(timedelta(hours=9))
            formatted_time = message.timestamp.astimezone(jst).strftime('%Y/%m/%d %H:%M:%S.%f')[:-3]
            append_to_csv(file_path, [formatted_time, message.author.name, message.content])
            log_message(f"Question detected: {message.content}")

if __name__ == "__main__":
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    bot = Bot()
    bot.run()
