"""
HTTP server wrapper for the inference service.
Allows the Node.js backend to call the inference service via REST API.
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
import os
import socket
from ultralytics import YOLO
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

app = Flask(__name__)
CORS(app)

# Global model instance
MODEL = None
# Switched to Medium model for better feature extraction (was yolov8n-cls.pt)
MODEL_PATH = os.getenv("MODEL_PATH", "./models/yolov8m-cls.pt")

def load_model():
    """Load the YOLO model once at startup."""
    global MODEL
    if MODEL is None:
        if not os.path.exists(MODEL_PATH):
            raise FileNotFoundError(f"Model not found at {MODEL_PATH}")
        MODEL = YOLO(MODEL_PATH)
        print(f"✓ Model loaded from {MODEL_PATH}")
        print(f"✓ Classes: {list(MODEL.names.values())}")
    return MODEL

def get_lan_ip():
    """Attempt to find the local LAN IP address (starts with 192.168.)."""
    try:
        # First try finding a 192.168 address from all interfaces
        hostname = socket.gethostname()
        for ip in socket.gethostbyname_ex(hostname)[2]:
            if ip.startswith("192.168."):
                return ip
        
        # Fallback: connect to external server to see which interface is used
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint."""
    return jsonify({"status": "ok", "service": "textile-cone-inspector"})

@app.route('/api/model-info', methods=['GET'])
def model_info():
    """Get model information including class names."""
    try:
        model = load_model()
        library = load_pattern_library() # Ensure library is loaded
        
        if library:
            classes = list(library.keys())
            class_mapping = {str(i): k for i, k in enumerate(classes)}
        else:
            classes = list(model.names.values())
            class_mapping = {str(k): v for k, v in model.names.items()}
            
        return jsonify({
            "model_path": MODEL_PATH,
            "model_type": "YOLOv8 Classification (Embedding)",
            "classes": classes,
            "num_classes": len(classes),
            "class_mapping": class_mapping
        })
    except Exception as e:
        print(f"Error in model_info: {e}")
        return jsonify({"error": str(e)}), 500

    except Exception as e:
        return jsonify({"error": str(e)}), 500

# -------------------------------------------------------------------------
# NEW: Feature Extraction & Cosine Similarity Logic
# -------------------------------------------------------------------------
import numpy as np
import cv2
from sklearn.metrics.pairwise import cosine_similarity
import torch

# Load pattern library
PATTERN_LIBRARY_PATH = os.getenv("PATTERN_LIBRARY_PATH", "./models/Two_pattern_base.npy")
PATTERN_LIBRARY = None

def load_pattern_library():
    global PATTERN_LIBRARY
    if PATTERN_LIBRARY is None:
        try:
            if os.path.exists(PATTERN_LIBRARY_PATH):
                PATTERN_LIBRARY = np.load(PATTERN_LIBRARY_PATH, allow_pickle=True).item()
                print(f"✓ Pattern library loaded from {PATTERN_LIBRARY_PATH}")
                print(f"  Patterns: {list(PATTERN_LIBRARY.keys())}")
            else:
                print(f"⚠️ Pattern library not found at {PATTERN_LIBRARY_PATH}")
                PATTERN_LIBRARY = {}
        except Exception as e:
            print(f"CRITICAL ERROR loading pattern library: {e}")
            # Do NOT return empty dict if file exists but failed to load. 
            # This prevents overwriting existing data with empty dict.
            raise e
    return PATTERN_LIBRARY

@app.route('/api/classify', methods=['POST'])
def classify():
    """Classify a cone tip image using embedding comparison."""
    try:
        data = request.json
        if 'image_path' not in data:
            return jsonify({"error": "Missing image_path"}), 400
        
        image_path = data['image_path']
        # Default high threshold for cosine similarity
        default_threshold = float(os.getenv('CONFIDENCE_THRESHOLD', '0.90'))
        threshold = data.get('confidence_threshold', default_threshold)
        
        # Path resolution logic (same as before)
        if not (os.path.isabs(image_path) and os.path.exists(image_path)):
            script_dir = os.path.dirname(os.path.abspath(__file__))
            project_root = os.path.dirname(script_dir)
            if not os.path.isabs(image_path):
                image_path = os.path.join(project_root, image_path)
        
        if not os.path.exists(image_path):
            return jsonify({"error": f"Image not found: {image_path}"}), 404
            
        model = load_model()
        library = load_pattern_library()
        
        import time
        start_time = time.time()
        
        # 1. Extract Embedding
        # .embed() returns a list of tensors; take first
        results = model.embed(image_path)
        test_vector = results[0].cpu().numpy().reshape(1, -1)
        
        # 2. Compare against library
        best_match = "UNKNOWN_NEW_PATTERN"
        highest_score = 0.0
        
        if library:
            print(f"[INFERENCE] Comparing {image_path} against {len(library)} patterns:")
            for pattern_name, ref_vector in library.items():
                # Ensure ref_vector is 2D
                score = cosine_similarity(test_vector, ref_vector.reshape(1, -1))[0][0]
                print(f"  - {pattern_name}: {score:.4f}")
                if score > highest_score:
                    highest_score = float(score)
                    best_match = pattern_name
        else:
            print("[INFERENCE] Warning: Pattern library is empty")
            
        # 3. Threshold check
        is_new_pattern = False
        if highest_score < threshold:
            # We return the best guess but flag it, or return "NEW_PATTERN_DETECTED"?
            # User code returns "NEW_PATTERN_DETECTED" as the label
            best_match = "NEW_PATTERN_DETECTED"
            is_new_pattern = True
            
        end_time = time.time()
        inference_time_ms = int((end_time - start_time) * 1000)
        
        print(f"[INFERENCE] Image: {image_path}")
        print(f"[INFERENCE] Best Match: {best_match} (score: {highest_score:.4f})")
        
        response = {
            "predicted_class": best_match,
            "confidence": highest_score,
            "inference_time_ms": inference_time_ms,
            "model_version": "yolov8-embedding",
            "is_new_pattern": is_new_pattern
        }
        return jsonify(response)

    except Exception as e:
        print(f"[INFERENCE] Error: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/register-pattern', methods=['POST'])
def register_pattern():
    """
    Register a new pattern by processing sample images.
    Input: { "pattern_name": "Name", "image_paths": ["/path/to/img1.jpg", ...] }
    """
    try:
        data = request.json
        pattern_name = data.get('pattern_name')
        image_paths = data.get('image_paths', [])
        
        if not pattern_name or not image_paths:
            return jsonify({"error": "Missing pattern_name or image_paths"}), 400
            
        print(f"🔄 Processing {len(image_paths)} samples for: {pattern_name}")
        
        model = load_model()
        vectors = []
        
        for img_path in image_paths:
            # Resolve path if relative (assuming relative to project root or similar logic as before)
            if not (os.path.isabs(img_path) and os.path.exists(img_path)):
                script_dir = os.path.dirname(os.path.abspath(__file__))
                project_root = os.path.dirname(script_dir)
                if not os.path.isabs(img_path):
                    img_path = os.path.join(project_root, img_path)

            if not os.path.exists(img_path):
                print(f"⚠️ Image not found: {img_path}, skipping.")
                continue
                
            # Extract embedding
            results = model.embed(img_path)
            # Take the first result's embedding
            vector = results[0].cpu().numpy().flatten()
            vectors.append(vector)
            
        if not vectors:
            return jsonify({"error": "No valid features extracted from provided images"}), 400
            
        if not vectors:
            return jsonify({"error": "No valid features extracted from provided images"}), 400
            
        # Compute mean vector
        mean_vector = np.mean(vectors, axis=0)
        
        # Force reload from disk to ensure we have the latest data and are not overwriting with stale memory
        global PATTERN_LIBRARY
        PATTERN_LIBRARY = None
        library = load_pattern_library()
        
        library[pattern_name] = mean_vector
        
        # Save to disk
        np.save(PATTERN_LIBRARY_PATH, library)
        print(f"✅ Success! '{pattern_name}' registered with mean vector.")
        
        return jsonify({
            "status": "success", 
            "message": f"Registered pattern '{pattern_name}' with {len(vectors)} samples.",
            "pattern_name": pattern_name,
            "samples_processed": len(vectors)
        })
        
    except Exception as e:
        print(f"ERROR registering pattern: {e}")
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    port = int(os.getenv('PORT', 5001))
    host = os.getenv('HOST', '0.0.0.0')
    use_https = os.getenv('USE_HTTPS', 'true').lower() == 'true'
    
    # Suppress Flask banner
    import flask.cli
    flask.cli.show_server_banner = lambda *args: None

    # Load model at startup
    try:
        load_model()
        load_pattern_library()
    except Exception as e:
        print(f"Warning: Could not load model/library at startup: {e}")
        print("Model will be loaded on first request")
    
    # Start server with HTTPS if enabled
    if use_https:
        cert_file = os.getenv('TLS_CERT_PATH', './certs/inference-cert.pem')
        key_file = os.getenv('TLS_KEY_PATH', './certs/inference-key.pem')
        
        # Check if certificate files exist
        if os.path.exists(cert_file) and os.path.exists(key_file):
            lan_ip = get_lan_ip()
            print(f"✓ HTTPS server running on https://{host}:{port}")
            print(f"  Certificate: {cert_file}")
            print(f"  Accessible at: https://{lan_ip}:{port}")
            app.run(host=host, port=port, debug=False, ssl_context=(cert_file, key_file))
        else:
            print(f"⚠️  Certificate files not found, falling back to HTTP")
            print(f"  Run: ./generate-ssl-certs.sh (or .ps1 on Windows)")
            print(f"Server running on http://{host}:{port}")
            app.run(host=host, port=port, debug=False)
    else:
        lan_ip = get_lan_ip()
        print(f"Server running on http://{host}:{port}")
        print(f"Accessible at: http://{lan_ip}:{port}")
        app.run(host=host, port=port, debug=False)
