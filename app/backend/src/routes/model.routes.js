import express from 'express';
import multer from 'multer';
import fs from 'fs';
import path from 'path';
import { authenticate } from '../middleware/auth.js';
import { config } from '../config.js';

const router = express.Router();

// Setup Multer for pattern uploads
const storage = multer.diskStorage({
  destination: (req, file, cb) => {
    const patternName = req.body.patternName || 'unknown';
    // Sanitize pattern name to be safe for directory name
    const safeName = patternName.replace(/[^a-zA-Z0-9_-]/g, '_');
    const dir = path.join(process.cwd(), 'uploads', 'patterns', safeName);

    if (!fs.existsSync(dir)) {
      fs.mkdirSync(dir, { recursive: true });
    }
    cb(null, dir);
  },
  filename: (req, file, cb) => {
    cb(null, Date.now() + '-' + file.originalname);
  }
});

const upload = multer({
  storage: storage,
  limits: { fileSize: 10 * 1024 * 1024 }, // 10MB limit
  fileFilter: (req, file, cb) => {
    if (file.mimetype.startsWith('image/')) {
      cb(null, true);
    } else {
      cb(new Error('Only images are allowed'));
    }
  }
});

router.use(authenticate);

// Get model classes from YOLO inference service
router.get('/classes', async (req, res, next) => {
  try {
    // Temporarily disable SSL verification for self-signed certificates
    const originalRejectUnauthorized = process.env.NODE_TLS_REJECT_UNAUTHORIZED;
    process.env.NODE_TLS_REJECT_UNAUTHORIZED = '0';

    const response = await fetch(`${config.inference.serviceUrl}/api/model-info`, {
      method: 'GET',
      signal: AbortSignal.timeout(5000)
    });

    // Restore original setting
    if (originalRejectUnauthorized !== undefined) {
      process.env.NODE_TLS_REJECT_UNAUTHORIZED = originalRejectUnauthorized;
    } else {
      delete process.env.NODE_TLS_REJECT_UNAUTHORIZED;
    }

    if (!response.ok) {
      throw new Error('Failed to fetch model info');
    }

    const modelInfo = await response.json();

    res.json({
      classes: modelInfo.classes || [],
      num_classes: modelInfo.num_classes || 0,
      model_type: modelInfo.model_type || 'YOLO',
      class_mapping: modelInfo.class_mapping || {}
    });

  } catch (error) {
    console.error('Error fetching model classes:', error);
    // Return empty array if service unavailable
    res.json({
      classes: [],
      num_classes: 0,
      error: error.message
    });
  }
});

// Register new pattern
router.post('/register', upload.array('files', 20), async (req, res) => {
  try {
    const { patternName } = req.body;
    const files = req.files;

    if (!patternName) {
      return res.status(400).json({ error: 'patternName is required' });
    }

    if (!files || files.length === 0) {
      return res.status(400).json({ error: 'No images uploaded' });
    }

    // Get absolute paths of uploaded files
    const imagePaths = files.map(f => f.path);

    console.log(`Registering pattern '${patternName}' with ${imagePaths.length} images`);

    // Call inference service
    // Temporarily disable SSL verification
    const originalRejectUnauthorized = process.env.NODE_TLS_REJECT_UNAUTHORIZED;
    process.env.NODE_TLS_REJECT_UNAUTHORIZED = '0';

    const response = await fetch(`${config.inference.serviceUrl}/api/register-pattern`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        pattern_name: patternName,
        image_paths: imagePaths
      })
    });

    // Restore SSL setting
    if (originalRejectUnauthorized !== undefined) {
      process.env.NODE_TLS_REJECT_UNAUTHORIZED = originalRejectUnauthorized;
    } else {
      delete process.env.NODE_TLS_REJECT_UNAUTHORIZED;
    }

    if (!response.ok) {
      const errText = await response.text();
      throw new Error(`Inference service error: ${errText}`);
    }

    const result = await response.json();
    res.json(result);

  } catch (error) {
    console.error('Registration error:', error);
    res.status(500).json({ error: error.message });
  }
});

export default router;
