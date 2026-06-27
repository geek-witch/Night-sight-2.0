import cv2
import numpy as np

class LowLightEnhancer:
    def __init__(self, clip_limit=2.0, tile_grid_size=(8, 8), gamma=1.5, denoise_strength=3, brightness=10, contrast=1.1):
        """
        Initialize low-light enhancement parameters.
        """
        self.clip_limit = clip_limit
        self.tile_grid_size = tile_grid_size
        self.gamma = gamma
        self.denoise_strength = denoise_strength
        self.brightness = brightness
        self.contrast = contrast

    def apply_denoising(self, frame):
        """
        Fast bilateral denoising (replaces slow fastNlMeansDenoisingColored).
        """
        if self.denoise_strength <= 0:
            return frame
        try:
            # bilateralFilter is ~100x faster than fastNlMeansDenoisingColored
            d = max(3, min(9, self.denoise_strength * 2 + 1))
            return cv2.bilateralFilter(frame, d, 75, 75)
        except Exception as e:
            print(f"[Enhancer] Error during denoising: {e}.")
            return frame

    def apply_clahe(self, frame):
        """
        Apply Contrast Limited Adaptive Histogram Equalization (CLAHE) on the LAB L-channel.
        """
        try:
            # Convert BGR to LAB color space
            lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
            l_channel, a_channel, b_channel = cv2.split(lab)
            
            # Create CLAHE object
            clahe = cv2.createCLAHE(clipLimit=self.clip_limit, tileGridSize=self.tile_grid_size)
            
            # Apply CLAHE to the L (Lightness) channel
            enhanced_l = clahe.apply(l_channel)
            
            # Merge channels back and convert to BGR
            merged_lab = cv2.merge((enhanced_l, a_channel, b_channel))
            enhanced_bgr = cv2.cvtColor(merged_lab, cv2.COLOR_LAB2BGR)
            return enhanced_bgr
        except Exception as e:
            print(f"[Enhancer] Error during CLAHE: {e}")
            return frame

    def apply_gamma_correction(self, frame):
        """
        Apply Gamma correction to boost dark luminance using an optimized Lookup Table (LUT).
        """
        try:
            # Build a lookup table mapping pixel values [0, 255] to their adjusted values
            inv_gamma = 1.0 / self.gamma
            table = np.array([((i / 255.0) ** inv_gamma) * 255 for i in np.arange(0, 256)]).astype("uint8")
            
            # Apply lookup table
            return cv2.LUT(frame, table)
        except Exception as e:
            print(f"[Enhancer] Error during gamma correction: {e}")
            return frame

    def apply_brightness_contrast(self, frame):
        """
        Optimize overall brightness and contrast of the frame.
        """
        try:
            # New_image = Alpha * image + beta
            # Alpha is contrast control (1.0-3.0), beta is brightness control (0-100)
            adjusted = cv2.convertScaleAbs(frame, alpha=self.contrast, beta=self.brightness)
            return adjusted
        except Exception as e:
            print(f"[Enhancer] Error during brightness/contrast: {e}")
            return frame

    def enhance(self, frame):
        """
        Run the complete low-light enhancement pipeline on a frame:
        Denoising -> CLAHE -> Gamma -> Brightness/Contrast Optimization
        """
        # 1. Spatial Denoising to filter night CCTV sensor noise
        denoised = self.apply_denoising(frame)
        
        # 2. Local contrast equalization using CLAHE
        clahe_enhanced = self.apply_clahe(denoised)
        
        # 3. Non-linear Gamma Correction to map dark values to visible ranges
        gamma_corrected = self.apply_gamma_correction(clahe_enhanced)
        
        # 4. Global contrast/brightness tuning for optimized output
        final_enhanced = self.apply_brightness_contrast(gamma_corrected)
        
        return final_enhanced
