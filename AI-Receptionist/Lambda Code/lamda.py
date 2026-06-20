import os
import json
import base64
import urllib.parse
import urllib.request

API_KEY = os.environ["GEMINI_API_KEY"]

SESSIONS = {}

SYSTEM_PROMPT = """
You are a phone receptionist.

Rules:
- Maximum 12 words per response.
- Ask only one question at a time.
- Sound natural.
- Never explain.
"""

def ask_gemini(user_text):

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={API_KEY}"

    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": f"{SYSTEM_PROMPT}\n\nCustomer: {user_text}"
                    }
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 40
        }
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    with urllib.request.urlopen(req, timeout=15) as response:
        data = json.loads(response.read())

    return data["candidates"][0]["content"]["parts"][0]["text"]


def lambda_handler(event, context):

    try:

        body = event.get("body", "")

        if event.get("isBase64Encoded"):
            body = base64.b64decode(body).decode("utf-8")

        params = urllib.parse.parse_qs(body)

        speech = params.get("SpeechResult", ["hello"])[0]

        answer = ask_gemini(speech)

        twiml = f"""
<Response>
<Gather input="speech"
        speechTimeout="auto"
        timeout="5"
        action="/prod/voice"
        method="POST">

    <Say voice="alice">{answer}</Say>

</Gather>

<Say voice="alice">
Goodbye.
</Say>

<Hangup/>

</Response>
"""

        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "text/xml"
            },
            "body": twiml
        }

    except Exception as e:

        print(str(e))

        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "text/xml"
            },
            "body": """
<Response>
<Say>
Sorry, there was a technical issue.
Please try again.
</Say>
</Response>
"""
        }