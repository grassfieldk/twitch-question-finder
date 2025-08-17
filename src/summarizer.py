import os
import json
import argparse
import secrets
import time
from collections import Counter
from datetime import datetime, timedelta
import google.generativeai as genai
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

OUTPUT_DIR = './output'
SUMMARY_FILE = './output/summary.json'

# Configure Gemini API
genai.configure(api_key=os.getenv('GEMINI_API_KEY'))
model = genai.GenerativeModel('gemini-2.0-flash')

# Rate limiting configuration (80% of Gemini 2.0 Flash limit: 15 RPM -> 12 RPM)
REQUEST_INTERVAL = 5.0  # seconds between requests

def generate_random_id():
    return secrets.token_hex(3)  # 3 bytes = 6 hex characters

def is_general_question(question):
    """
    Use Gemini AI to determine if a question is general and has a fixed answer

    Args:
        question (str): The question to analyze

    Returns:
        bool: True if the question is general, False otherwise
    """
    prompt = f"""
以下の質問を分析してください：
質問: "{question}"

この質問が以下の条件を満たすかどうかを判定してください：
1. 一般的な質問である（個人的な基本情報について聞いている）
2. 回答がある程度固定される質問である
3. FAQ（よくある質問）として適している

判定結果を "YES" または "NO" の一言で答えてください。

例：
- "Are you Japanese?" → YES（国籍に関する一般的な質問）
- "What are you eating?" → NO（その時々で変わる質問）
- "好きなアニメは？" → YES（個人の基本的な好みに関する質問）
- "これなんてゲーム？" → NO（その時々で変わる質問）

判定:
"""

    try:
        response = model.generate_content(prompt)
        time.sleep(REQUEST_INTERVAL)  # Rate limiting

        if response.text and response.text.strip().upper() == "YES":
            return True
        else:
            return False
    except Exception as e:
        print(f"Error in AI filtering: {e}")
        time.sleep(REQUEST_INTERVAL)  # Rate limiting even on error
        return False

def group_question(question, existing_groups):
    """
    Use Gemini AI to group a question with existing groups or create a new one

    Args:
        question (str): The question to group
        existing_groups (list): List of existing question groups

    Returns:
        dict: The grouped question with English and Japanese versions
    """

    prompt = f"""
以下の質問を分析し、既存の質問グループと同じ意図かどうかを判定してください：

新しい質問: "{question}"

既存の質問グループ:
{chr(10).join([f"ID:{group['id']}: {group['questionEn']}" for group in existing_groups]) if existing_groups else "（既存の質問はありません）"}

判定ルール：
1. 言い回しや言語が違うだけで同じ内容の質問は同一とみなす
2. 質問内容が異なっても、同じ回答を引き出す質問は同一とみなす
   例：「日本人ですか？」「アメリカ人ですか？」→ どちらも国籍について聞いている

回答形式：
- 既存の質問と同じ意図の場合：その質問のIDをそのまま返す（例：「a1b2c3」）
- 新しい質問の場合：以下のJSON形式で返す

```json
{{
  "questionEn": "英語での一般化された質問文",
  "questionJp": "日本語での一般化された質問文"
}}
```

回答:
"""

    try:
        response = model.generate_content(prompt)
        time.sleep(REQUEST_INTERVAL)  # Rate limiting
        result = response.text.strip()

        # Check if it matches an existing question by ID
        result_stripped = result.strip()
        # Check if result looks like a 6-character hex ID
        if len(result_stripped) == 6 and all(c in '0123456789abcdef' for c in result_stripped.lower()):
            for group in existing_groups:
                if group.get('id') == result_stripped.lower():
                    return group

        # Check if it matches an existing question by text (fallback)
        for group in existing_groups:
            if group['questionEn'].lower() in result.lower():
                return group

        # Try to parse as JSON for new question
        try:
            # Extract JSON from the response
            if "```json" in result:
                json_start = result.find("```json") + 7
                json_end = result.find("```", json_start)
                json_str = result[json_start:json_end].strip()
            else:
                json_str = result

            parsed = json.loads(json_str)
            # Generate unique random ID
            new_id = generate_random_id()
            # Ensure ID is unique
            existing_ids = {group.get('id') for group in existing_groups}
            while new_id in existing_ids:
                new_id = generate_random_id()

            return {
                "id": new_id,
                "questionEn": parsed.get("questionEn", question),
                "questionJp": parsed.get("questionJp", ""),
                "count": 0
            }
        except Exception:
            # Fallback: create a basic entry
            new_id = generate_random_id()
            existing_ids = {group.get('id') for group in existing_groups}
            while new_id in existing_ids:
                new_id = generate_random_id()

            return {
                "id": new_id,
                "questionEn": question,
                "questionJp": "",
                "count": 0
            }

    except Exception as e:
        print(f"Error in AI grouping: {e}")
        time.sleep(REQUEST_INTERVAL)  # Rate limiting even on error
        new_id = generate_random_id()
        existing_ids = {group.get('id') for group in existing_groups}
        while new_id in existing_ids:
            new_id = generate_random_id()

        return {
            "id": new_id,
            "questionEn": question,
            "questionJp": "",
            "count": 0
        }

def read_json(file_path):
    """Read JSON file and return its content"""
    if not os.path.exists(file_path):
        return []
    with open(file_path, mode='r', encoding='utf-8') as file:
        return json.load(file)

def write_json(file_path, data):
    """Write data to JSON file"""
    with open(file_path, mode='w', encoding='utf-8') as file:
        json.dump(data, file, ensure_ascii=False, indent=2)

def summarize_questions(days_ago=1):
    """
    Summarize questions from the specified day's CSV file using Gemini AI

    Args:
        days_ago (int): Number of days ago to process (default: 1)
    """
    # Determine the target date
    target_date = (datetime.now() - timedelta(days=days_ago)).strftime('%Y-%m-%d')
    input_file = os.path.join(OUTPUT_DIR, f'{target_date}.csv')

    # Check if input file exists
    if not os.path.exists(input_file):
        print(f"No data found for {target_date}")
        return

    # Read questions from the input file
    print(f"Reading questions from {input_file}")
    with open(input_file, mode='r', encoding='utf-8') as file:
        rows = [line.strip().split(',') for line in file.readlines()]

    # Extract questions (skip header)
    questions = [row[2] for row in rows[1:] if len(row) > 2]
    print(f"Found {len(questions)} questions")

    # Filter questions using AI
    print("Filtering questions using Gemini AI...")
    general_questions = []
    for question in questions:
        if is_general_question(question):
            general_questions.append(question)
        else:
            print(f"Excluded: {question}")

    print(f"Filtered to {len(general_questions)} general questions")

    # Count occurrences
    question_counts = Counter(general_questions)

    # Read existing summary data
    summary_data = read_json(SUMMARY_FILE)

    # Group questions using AI
    print("Grouping questions using Gemini AI...")
    updated_groups = {}

    # Build existing groups dictionary using id as key
    for group in summary_data:
        # Add id field if it doesn't exist (for backward compatibility)
        if 'id' not in group:
            new_id = generate_random_id()
            existing_ids = {g.get('id') for g in summary_data if 'id' in g}
            while new_id in existing_ids:
                new_id = generate_random_id()
            group['id'] = new_id
        updated_groups[group['id']] = group

    # Process each unique question
    for question, count in question_counts.items():
        print(f"Processing: {question} (count: {count})")
        grouped_question = group_question(question, summary_data)

        key = grouped_question['id']
        if key in updated_groups:
            updated_groups[key]['count'] += count
        else:
            grouped_question['count'] = count
            updated_groups[key] = grouped_question

    # Convert to list and write to file
    updated_summary = list(updated_groups.values())
    write_json(SUMMARY_FILE, updated_summary)

    print(f"Summary updated for {target_date}")
    print(f"Total question groups: {len(updated_summary)}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('days', type=int, nargs='?', default=1)

    args = parser.parse_args()
    summarize_questions(args.days)
