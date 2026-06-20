import os
import json
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
import uvicorn

app = FastAPI()

@app.get("/")
async def root():
    return {"message": "FastAPI WebSocket Server is running. Ready for Twilio Media Streams."}

@app.websocket("/media-stream")
async def websocket_endpoint(websocket: WebSocket):
    """
    WebSocket endpoint for handling Twilio Media Streams and integrating with Gemini Live API.
    """
    await websocket.accept()
    print("Client connected")
    
    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            
            event = msg.get("event")
            
            if event == "connected":
                print("Twilio media stream connected")
            elif event == "start":
                print(f"Media stream started")
            elif event == "media":
                # Audio payload received from Twilio (base64 encoded mu-law audio)
                payload = msg.get("media", {}).get("payload")
                
                # TODO: Stream audio to Gemini Live API here
                # TODO: Retrieve response from Gemini Live API
                # TODO: Send response back to Twilio (base64 encoded audio payload)
                pass
            elif event == "stop":
                print("Twilio media stream stopped")
                break
                
    except WebSocketDisconnect:
        print("WebSocket disconnected")
    except Exception as e:
        print(f"Error handling WebSocket: {e}")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port)
