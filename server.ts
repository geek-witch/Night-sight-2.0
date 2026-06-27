import express from "express";
import path from "path";
import fs from "fs";
import multer from "multer";
import { createServer as createViteServer } from "vite";

const app = express();
const PORT = 3000;

// Resolve paths
const __dirname = path.resolve();
const UPLOADS_DIR = path.join(__dirname, "server", "uploads");
const OUTPUTS_DIR = path.join(__dirname, "server", "outputs");

// Ensure required directories exist
if (!fs.existsSync(UPLOADS_DIR)) {
  fs.mkdirSync(UPLOADS_DIR, { recursive: true });
}
if (!fs.existsSync(OUTPUTS_DIR)) {
  fs.mkdirSync(OUTPUTS_DIR, { recursive: true });
}

// Enable JSON and URL-encoded body parsers
app.use(express.json({ limit: "50mb" }));
app.use(express.urlencoded({ extended: true, limit: "50mb" }));

// Configure Multer for secure video file uploads
const storage = multer.diskStorage({
  destination: (req, file, cb) => {
    cb(null, UPLOADS_DIR);
  },
  filename: (req, file, cb) => {
    const ext = path.extname(file.originalname);
    const uniqueSuffix = Date.now() + "-" + Math.round(Math.random() * 1e9);
    cb(null, `cctv-${uniqueSuffix}${ext}`);
  },
});

const upload = multer({
  storage,
  limits: {
    fileSize: 100 * 1024 * 1024, // 100 MB max upload limit
  },
  fileFilter: (req, file, cb) => {
    const allowedExtensions = [".mp4", ".avi", ".mov", ".mkv"];
    const ext = path.extname(file.originalname).toLowerCase();
    if (allowedExtensions.includes(ext)) {
      cb(null, true);
    } else {
      cb(new Error("Invalid file type. Supported formats: MP4, AVI, MOV, MKV"));
    }
  },
});

// Clean up old files periodically (keep files for at most 1 hour to manage disk space)
function cleanOldFiles() {
  const dirs = [UPLOADS_DIR, OUTPUTS_DIR];
  const maxAge = 60 * 60 * 1000; // 1 hour
  const now = Date.now();

  dirs.forEach((dir) => {
    try {
      if (!fs.existsSync(dir)) return;
      const files = fs.readdirSync(dir);
      files.forEach((file) => {
        const filePath = path.join(dir, file);
        const stats = fs.statSync(filePath);
        if (now - stats.mtimeMs > maxAge) {
          fs.unlinkSync(filePath);
          console.log(`[GC] Deleted old file: ${file}`);
        }
      });
    } catch (err) {
      console.error(`Error in GC cleaning old files for ${dir}:`, err);
    }
  });
}

// Run GC clean-up every 15 minutes
setInterval(cleanOldFiles, 15 * 60 * 1000);

// API Endpoints

// Serve uploaded and output videos directly
app.use("/uploads", express.static(UPLOADS_DIR));
app.use("/outputs", express.static(OUTPUTS_DIR));
app.use("/api/uploads", express.static(UPLOADS_DIR));
app.use("/api/outputs", express.static(OUTPUTS_DIR));

// 1. Upload API (POST /upload and POST /api/upload)
const uploadHandler = (req: express.Request, res: express.Response) => {
  if (!req.file) {
    res.status(400).json({ error: "No video file was uploaded." });
    return;
  }

  res.json({
    success: true,
    message: "Video uploaded successfully to temporary storage.",
    filename: req.file.filename,
    originalName: req.file.originalname,
    path: `/uploads/${req.file.filename}`,
    size: req.file.size,
  });
};

app.post("/upload", upload.single("video"), uploadHandler);
app.post("/api/upload", upload.single("video"), uploadHandler);

// 2a. Process Stream API — proxies SSE from Python directly to browser in real time
const processStreamHandler = async (req: express.Request, res: express.Response) => {
  const { filename, settings } = req.body;

  if (!filename) { res.status(400).json({ error: "Missing filename." }); return; }

  const inputPath = path.join(UPLOADS_DIR, filename);
  if (!fs.existsSync(inputPath)) { res.status(404).json({ error: "File not found." }); return; }

  // Set SSE headers so browser receives events in real time
  res.setHeader("Content-Type", "text/event-stream");
  res.setHeader("Cache-Control", "no-cache");
  res.setHeader("Connection", "keep-alive");
  res.setHeader("Access-Control-Allow-Origin", "*");
  res.flushHeaders();

  const send = (data: object) => res.write(`data: ${JSON.stringify(data)}\n\n`);

  try {
    const pythonServiceUrl = "http://localhost:8000/process";
    const response = await fetch(pythonServiceUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename, settings }),
      signal: AbortSignal.timeout(600000),
    });

    if (response.ok && response.body) {
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines) {
          if (line.startsWith("data: ")) {
            res.write(line + "\n\n"); // forward raw SSE line immediately
          }
        }
      }
      res.end();
      return;
    }
  } catch (err: any) {
    console.log(`Python offline: ${err.message}`);
  }

  // Python offline — tell frontend to use hybrid mode
  send({ type: "done", success: true, mode: "hybrid",
         message: "Python offline. Use browser processing.",
         filename, settings: settings || {} });
  res.end();
};

app.post("/process-stream", processStreamHandler);
app.post("/api/process-stream", processStreamHandler);

// 2b. Process API (legacy — kept for compatibility)
const processHandler = async (req: express.Request, res: express.Response) => {
  const { filename, settings } = req.body;

  if (!filename) {
    res.status(400).json({ error: "Missing filename for processing." });
    return;
  }

  const inputPath = path.join(UPLOADS_DIR, filename);
  if (!fs.existsSync(inputPath)) {
    res.status(404).json({ error: `Uploaded video file ${filename} not found.` });
    return;
  }

  // Attempt to contact Python FastAPI Vision Service (SSE streaming)
  try {
    const pythonServiceUrl = "http://localhost:8000/process";
    console.log(`Forwarding to Python Vision Service (SSE)...`);

    const response = await fetch(pythonServiceUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename, settings }),
      signal: AbortSignal.timeout(600000),
    });

    if (response.ok && response.body) {
      // Collect all SSE events and find the final 'done' or 'error' event
      let lastDone: any = null;
      let lastError: any = null;
      const logs: any[] = [];

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        // Parse SSE lines
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          try {
            const event = JSON.parse(line.slice(6));
            if (event.type === "done") lastDone = event;
            else if (event.type === "error") lastError = event;
            else if (event.type === "log" || event.type === "progress") logs.push(event);
            // Log progress to Node console
            if (event.type === "progress") {
              console.log(`[Python] Frame ${event.frame}/${event.total} (${event.percent}%) elapsed: ${event.elapsed}s`);
            }
          } catch (_) {}
        }
      }

      if (lastDone) {
        res.json({ ...lastDone, logs });
        return;
      }
      if (lastError) {
        res.status(500).json({ error: lastError.detail, logs });
        return;
      }
    }
  } catch (err: any) {
    console.log(`Python Vision Service unavailable: ${err.message}. Falling back to hybrid mode.`);
  }

  // Hybrid fallback
  res.json({
    success: true,
    mode: "hybrid",
    message: "Python service offline. Starting browser-based processing.",
    filename,
    settings: settings || {},
  });
};

app.post("/process", processHandler);
app.post("/api/process", processHandler);

// 3. Save Processed Video (POST /api/process-completed)
// This endpoint receives the completed processed video from the frontend interactive engine
app.post("/api/process-completed", upload.single("processedVideo"), (req, res) => {
  if (!req.file) {
    res.status(400).json({ error: "No processed video file received." });
    return;
  }

  const { originalFilename } = req.body;
  const processedFilename = `enhanced-${originalFilename || req.file.filename}`;
  const finalPath = path.join(OUTPUTS_DIR, processedFilename);

  // Rename or copy to outputs folder with the standardized naming scheme
  try {
    fs.renameSync(req.file.path, finalPath);
    res.json({
      success: true,
      message: "Processed video successfully compiled and saved.",
      filename: processedFilename,
      path: `/outputs/${processedFilename}`,
    });
  } catch (err: any) {
    res.status(500).json({ error: "Failed to compile processed video file.", details: err.message });
  }
});

// 4. Download API (GET /download/:filename and GET /api/download/:filename)
const downloadHandler = (req: express.Request, res: express.Response) => {
  const { filename } = req.params;
  
  // Look in both outputs and uploads
  let filePath = path.join(OUTPUTS_DIR, filename);
  if (!fs.existsSync(filePath)) {
    filePath = path.join(UPLOADS_DIR, filename);
  }

  if (!fs.existsSync(filePath)) {
    res.status(404).send("File not found.");
    return;
  }

  res.setHeader("Content-Disposition", `attachment; filename="${filename}"`);
  res.setHeader("Content-Type", "video/mp4");
  
  const stream = fs.createReadStream(filePath);
  stream.pipe(res);
};

app.get("/download/:filename", downloadHandler);
app.get("/api/download/:filename", downloadHandler);

// Vite / static file serving integration
async function startServer() {
  if (process.env.NODE_ENV !== "production") {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: "spa",
    });
    app.use(vite.middlewares);
  } else {
    const distPath = path.join(__dirname, "dist");
    app.use(express.static(distPath));
    app.get("*", (req, res) => {
      res.sendFile(path.join(distPath, "index.html"));
    });
  }

  app.listen(PORT, "0.0.0.0", () => {
    console.log(`[Server] AI Surveillance dashboard running on http://localhost:${PORT}`);
  });
}

startServer();
