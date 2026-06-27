import os
import time
import requests
import cloudinary
import cloudinary.uploader
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

@app.route('/', methods=['GET'])
def home():
    return jsonify({"status": "success", "message": "StyleLens Backend is Running Perfectly!"}), 200

# 1. CLOUDINARY CONFIGURATION (Your Keys)
cloudinary.config(
    cloud_name = "dn6msysxw",  
    api_key = "337717168774893",        
    api_secret = "fpk5VTdpBodnS-w1v1LXlwQ-mPo",  
    secure = True
)

# 2. FAL.AI CONFIGURATION
FAL_API_KEY = "893aa9e5-3d34-4d7c-88ae-846728ad0587:c4da6d5ea7e66f6eb559fb07f49ba451"
FAL_QUEUE_URL = "https://queue.fal.run/fal-ai/fashn/tryon/v1.6"

UPLOAD_DIR = 'uploads'
os.makedirs(UPLOAD_DIR, exist_ok=True)

# NEW FIX: Dictionary to save URLs provided by FAL.ai
TASK_STORE = {}

def upload_to_cloudinary(file_path):
    try:
        print(f"Cloudinary Uploading: {os.path.basename(file_path)}")
        response = cloudinary.uploader.upload(file_path)
        return response.get('secure_url')
    except Exception as e:
        print(f"Cloudinary Error: {e}")
        return None

def extract_result_url(response_data):
    if not response_data: return None
    if 'images' in response_data and len(response_data['images']) > 0:
        return response_data['images'][0].get('url')
    if 'output' in response_data and isinstance(response_data['output'], dict):
        return response_data['output'].get('image')
    if 'image_url' in response_data:
        return response_data['image_url']
    if 'result' in response_data and isinstance(response_data['result'], dict):
        return response_data['result'].get('url')
    return None

# STEP 1: START THE AI TASK

@app.route('/api/try-on/start', methods=['POST'])
def start_tryon_task():
    try:
        if 'user_image' not in request.files or 'garment_image' not in request.files:
            return jsonify({"error": "Images missing"}), 400

        selected_category = request.form.get('category', 'one-pieces')
        print(f"Category Selected: {selected_category}")
        
        user_file = request.files['user_image']
        garm_file = request.files['garment_image']

        timestamp = int(time.time() * 1000)
        u_path = os.path.join(UPLOAD_DIR, f"u_{timestamp}.jpg")
        g_path = os.path.join(UPLOAD_DIR, f"g_{timestamp}.jpg")
        
        user_file.save(u_path)
        garm_file.save(g_path)

        u_url = upload_to_cloudinary(u_path)
        g_url = upload_to_cloudinary(g_path)

        if os.path.exists(u_path): os.remove(u_path)
        if os.path.exists(g_path): os.remove(g_path)

        headers = {
            "Authorization": f"Key {FAL_API_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }
        
        payload = {
            "model_image": u_url,
            "garment_image": g_url,
            "category": selected_category,
            "mode": "balanced"
        }

        print(f"Sending Request to FAL.ai...")
        resp = requests.post(FAL_QUEUE_URL, json=payload, headers=headers, timeout=30)
        
        if resp.status_code not in [200, 201, 202]:
            print(f"API Error: {resp.text}")
            return jsonify({"error": "Failed to start task"}), 400

        data = resp.json()
        task_id = data.get('request_id')
        
        # VERY IMPORTANT LOGIC: Saving the EXACT URLs from FAL.ai
        status_url = data.get('status_url', f"https://queue.fal.run/fal-ai/fashn/tryon/v1.6/requests/{task_id}/status")
        response_url = data.get('response_url', f"https://queue.fal.run/fal-ai/fashn/tryon/v1.6/requests/{task_id}")

        TASK_STORE[task_id] = {
            "status_url": status_url,
            "response_url": response_url
        }
        
        print(f"Task Started! ID: {task_id}")
        return jsonify({"status": "started", "task_id": task_id}), 202

    except Exception as e:
        print(f"Exception: {str(e)}")
        return jsonify({"error": str(e)}), 500

# STEP 2: CHECK TASK STATUS (Using Exact Provided URLs)

@app.route('/api/try-on/status/<task_id>', methods=['GET'])
def check_tryon_status(task_id):
    try:
        headers = {
            "Authorization": f"Key {FAL_API_KEY}",
            "Accept": "application/json"
        }
        
        # Extract exact URLs from memory
        task_info = TASK_STORE.get(task_id)
        if not task_info:
            print(f"Task ID {task_id} not found in memory!")
            return jsonify({"status": "processing"}), 202

        status_url = task_info['status_url']
        response_url = task_info['response_url']

        print(f"Checking Status...")
        
        # Check STATUS first (This will not throw a 405 error)
        resp = requests.get(status_url, headers=headers, timeout=10)
        
        if resp.status_code == 200:
            data = resp.json()
            current_status = data.get('status', '').upper()
            print(f"AI Status: {current_status}")
            
            if current_status == "COMPLETED":
                print(f"Task COMPLETE! Fetching final image now...")
                # Now perform a GET request on RESULT URL to extract the result
                res_resp = requests.get(response_url, headers=headers, timeout=10)
                res_data = res_resp.json()
                
                result_url = extract_result_url(res_data)
                
                if result_url:
                    print(f"Success! Final Image Link: {result_url}")
                    return jsonify({"status": "success", "result_url": result_url}), 200
                else:
                    print(f"Result URL not found: {res_data}")
                    return jsonify({"status": "processing"}), 202
            
            elif current_status in ["IN_QUEUE", "IN_PROGRESS", "PROCESSING"]:
                return jsonify({"status": "processing"}), 202
                
        elif resp.status_code in [202, 404]:
            # Currently processing
            return jsonify({"status": "processing"}), 202
            
        else:
            print(f"Unexpected FAL code: {resp.status_code} - {resp.text}")
            return jsonify({"status": "processing"}), 202

    except Exception as e:
        print(f"Status check error: {str(e)}")
        return jsonify({"status": "processing"}), 202

if __name__ == '__main__':
    print("StyleLens 100% Fixed Backend LIVE!")
    app.run(host='0.0.0.0', port=5000)