import os
import json
import argparse
import secrets
import time
import glob
import google.generativeai as genai
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

OUTPUT_DIR = "./output"
SUMMARY_FILE = "./output/summary.json"

# Configure Gemini API
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel("gemini-2.0-flash")

# Rate limiting configuration (80% of Gemini 2.0 Flash limit: 15 RPM -> 12 RPM)
REQUEST_INTERVAL = 5.0  # seconds between requests
last_request_time = 0  # Track the last request time


def wait_for_rate_limit():
    """
    Wait for rate limit if necessary. Only waits if less than REQUEST_INTERVAL
    seconds have passed since the last request.
    """
    global last_request_time
    current_time = time.time()

    if last_request_time > 0:  # Skip on first request
        time_since_last = current_time - last_request_time
        if time_since_last < REQUEST_INTERVAL:
            sleep_time = REQUEST_INTERVAL - time_since_last
            time.sleep(sleep_time)

    last_request_time = time.time()


def generate_random_id():
    return secrets.token_hex(3)  # 3 bytes = 6 hex characters


def analyze_and_group_question(question, existing_groups):
    """
    Use Gemini to analyze if a question is general and group it with existing groups or create a new one
    """
    # Create a simplified list of existing questions for AI to compare
    existing_questions_list = []
    for group in existing_groups:
        en_part = group.get("questionEn", "")
        jp_part = group.get("questionJp", "")
        combined = f"{en_part} / {jp_part}".strip(" /")
        existing_questions_list.append(f"{group['id']}: {combined}")

    existing_questions_str = "\n".join(existing_questions_list)

    prompt = f"""
以下の質問を分析してください:
質問: "{question}"

まず、この質問が以下の条件を満たすかどうかを判定してください。
条件を満たさない場合は "SKIP" と回答してください。

条件:
- 個人に紐づく一般的な質問である（個人的な基本情報について聞いている）
- 回答がある程度固定される質問である
- 個人ウェブサイトに掲載する FAQ（よくある質問）として適している

除外（SKIP）基準:
- 公序良俗に反する質問（例: 「何カップですか？」「好きな体位は？」）
- デリケートな質問（例: 「どの党を支持してる？」「社会主義は悪だと思う？」）
- 一時的な話題（例: 今年の冬は何をする予定？」）
- 個人に紐づかない一般的な質問（例: 「東京都ニューヨークの時差は何時間？」「Is Japanese language difficult to learn?」）

条件を満たす場合は、既存の質問グループと比較して同じ意味の質問があるかどうかを判定してください。

既存の質問グループ:
{existing_questions_str}

判定基準:
- 言語が違うだけで同じ内容（例: 「日本人ですか？」と「Are you Japanese?」）
- 言い回しが違うだけで同じ内容（例: 「国籍は？」と「What is your nationality?」）
- 質問内容は異なるが同様の回答を引き出すもの（例: 「日本人ですか？」と「アメリカ人ですか？」→どちらも一般化すると「国籍はどこですか？」）

回答形式:
- 条件を満たさない場合: "SKIP"
- 既存グループと同じ場合: グループID（例: "a1b2c3"）
- 新しいグループの場合: 以下のJSON形式で一般化された質問文を作成（必ず英語、日本語両方の質問文を作成すること）

```json
{{
  "questionEn": "一般化された英語の質問文",
  "questionJp": "一般化された日本語の質問文"
}}
```

例:
- 「What are you eating?」「How are you?」「最近元気してる？」 → SKIP（その時々で回答が変わる質問）
- 「Are you serious?」「音小さくない？」" → SKIP（質問ではないもの、確認、同意を求めるようなものなど）
- 「日本人ですか？」「アメリカ人ですか？」→ {{"questionEn": "What is your nationality?", "questionJp": "国籍はなんですか？"}}
- 「好きなアニメは？」「What anime do you like?」→ {{"questionEn": "What is your favorite anime?", "questionJp": "好きなアニメはなんですか？"}}

回答:
"""

    try:
        wait_for_rate_limit()  # Rate limiting before request
        response = model.generate_content(prompt)
        result = response.text.strip()

        # Check if we should skip this question
        if result.upper() == "SKIP":
            return None

        # Check if it matches an existing question by ID
        if len(result) == 6 and all(c in "0123456789abcdef" for c in result.lower()):
            for group in existing_groups:
                if group.get("id") == result.lower():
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
            existing_ids = {group.get("id") for group in existing_groups}
            while new_id in existing_ids:
                new_id = generate_random_id()

            return {
                "id": new_id,
                "questionEn": parsed.get("questionEn", ""),
                "questionJp": parsed.get("questionJp", ""),
                "count": 0,
            }
        except Exception:
            # except Exception as json_error:
            # print(f"Failed to parse JSON response: {json_error}")
            # print(f"Gemini API Response: {result}")
            return None

    except Exception as e:
        print(f"Error in AI analysis: {e}")
        print(f"Skipping question: {question}")
        # No need for rate limiting on error since we didn't make a successful request
        return None


def read_json(file_path):
    """Read JSON file and return its content"""
    if not os.path.exists(file_path):
        return []
    with open(file_path, mode="r", encoding="utf-8") as file:
        return json.load(file)


def write_json(file_path, data):
    """Write data to JSON file"""
    with open(file_path, mode="w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def summarize_questions():
    """
    Summarize questions from all unprocessed CSV files in the output directory
    """
    # Find all CSV files matching the date pattern (yyyy-mm-dd.csv)
    csv_pattern = os.path.join(OUTPUT_DIR, "????-??-??.csv")
    unprocessed_files = glob.glob(csv_pattern)

    if not unprocessed_files:
        print("No unprocessed CSV files found")
        return

    print(f"Found {len(unprocessed_files)} unprocessed CSV files")

    # Read existing summary
    existing_summary = read_json(SUMMARY_FILE)

    # Process each CSV file
    for input_file in unprocessed_files:
        print(f"\nProcessing: {input_file}")

        # Check if input file exists
        if not os.path.exists(input_file):
            print(f"Input file not found: {input_file}")
            continue

        # Read input CSV
        import csv

        questions = []
        with open(input_file, mode="r", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            for row in reader:
                questions.append(row["Message"])

        print(f"Found {len(questions)} questions in {os.path.basename(input_file)}")

        # Analyze and group questions using Gemini
        print("Analyzing and grouping questions using Gemini...")
        question_groups = existing_summary.copy()

        def print_result(result):
            print(f"  Result: {result}")

        for question in questions:
            print(f"Processing: {question}")
            group = analyze_and_group_question(question, question_groups)

            # Skip if analysis failed or question should be excluded
            if group is None:
                print_result("Ignore")
                continue

            # Find if this group already exists in our list
            existing_group = None
            for i, existing in enumerate(question_groups):
                if existing.get("id") == group.get("id"):
                    existing_group = existing
                    break

            if existing_group:
                # Update count
                existing_group["count"] += 1
                print_result({group.get("id")})
            else:
                # Add new group
                group["count"] = 1
                question_groups.append(group)
                print_result("New")

        # Update existing_summary for next file
        existing_summary = question_groups

        # Save updated summary after processing each file
        write_json(SUMMARY_FILE, question_groups)
        print(f"Summary updated after processing: {os.path.basename(input_file)}")

        # Mark this file as processed by renaming it
        processed_filename = input_file.replace(".csv", "_.csv")
        os.rename(input_file, processed_filename)
        print(f"Marked as processed: {os.path.basename(processed_filename)}")


def main():
    parser = argparse.ArgumentParser(description="Summarize Twitch chat questions")
    parser.parse_args()
    summarize_questions()


if __name__ == "__main__":
    main()
