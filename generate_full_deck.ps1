Add-Type -AssemblyName System.Drawing

$outputPptx = "C:\NDT Thermography\Automated_Pulsed_Thermography_DeepLearning_PINN_Review.pptx"

# Initialize PowerPoint Application
$ppt = New-Object -ComObject PowerPoint.Application
$pres = $ppt.Presentations.Add([Microsoft.Office.Core.MsoTriState]::msoTrue)

# 16:9 Widescreen (960 x 540 points)
$pres.PageSetup.SlideWidth = 960
$pres.PageSetup.SlideHeight = 540

# Colors in OLE format
$colBg        = [System.Drawing.ColorTranslator]::ToOle([System.Drawing.Color]::FromArgb(10, 18, 36))     # Dark Navy
$colCard      = [System.Drawing.ColorTranslator]::ToOle([System.Drawing.Color]::FromArgb(18, 30, 58))     # Deep Blue Slate
$colCyan      = [System.Drawing.ColorTranslator]::ToOle([System.Drawing.Color]::FromArgb(0, 220, 255))    # Electric Cyan
$colWhite     = [System.Drawing.ColorTranslator]::ToOle([System.Drawing.Color]::FromArgb(250, 250, 255))  # Crisp White
$colBody      = [System.Drawing.ColorTranslator]::ToOle([System.Drawing.Color]::FromArgb(215, 225, 240))  # Off-White
$colSub       = [System.Drawing.ColorTranslator]::ToOle([System.Drawing.Color]::FromArgb(145, 175, 210))  # Muted Blue Gray
$colHighlight = [System.Drawing.ColorTranslator]::ToOle([System.Drawing.Color]::FromArgb(255, 195, 0))    # Warm Amber
$colBorder    = [System.Drawing.ColorTranslator]::ToOle([System.Drawing.Color]::FromArgb(35, 52, 90))

function Apply-SlideStyle($slide, $categoryTag, $slideTitle) {
    $slide.FollowMasterBackground = [Microsoft.Office.Core.MsoTriState]::msoFalse
    $slide.Background.Fill.Solid()
    $slide.Background.Fill.ForeColor.RGB = $colBg
    
    # Top Accent Line
    $topLine = $slide.Shapes.AddShape(1, 0, 0, 960, 4)
    $topLine.Fill.Solid(); $topLine.Fill.ForeColor.RGB = $colCyan
    $topLine.Line.Visible = [Microsoft.Office.Core.MsoTriState]::msoFalse
    
    # Category Tracker
    if ($categoryTag) {
        $tagBox = $slide.Shapes.AddTextbox(1, 40, 16, 880, 20)
        $tagBox.TextFrame.TextRange.Text = $categoryTag.ToUpper()
        $tagBox.TextFrame.TextRange.Font.Name = "Segoe UI"
        $tagBox.TextFrame.TextRange.Font.Size = 10
        $tagBox.TextFrame.TextRange.Font.Bold = [Microsoft.Office.Core.MsoTriState]::msoTrue
        $tagBox.TextFrame.TextRange.Font.Color.RGB = $colCyan
        $tagBox.TextFrame.MarginLeft = 0; $tagBox.TextFrame.MarginTop = 0
    }
    
    # Slide Title
    if ($slideTitle) {
        $titleBox = $slide.Shapes.AddTextbox(1, 40, 36, 880, 38)
        $titleBox.TextFrame.TextRange.Text = $slideTitle
        $titleBox.TextFrame.TextRange.Font.Name = "Segoe UI Semibold"
        $titleBox.TextFrame.TextRange.Font.Size = 19
        $titleBox.TextFrame.TextRange.Font.Color.RGB = $colWhite
        $titleBox.TextFrame.MarginLeft = 0; $titleBox.TextFrame.MarginTop = 0
    }
}

function Add-Card($slide, $left, $top, $width, $height, $headerText, $bulletItems, $isHighlight = $false) {
    $rect = $slide.Shapes.AddShape(1, $left, $top, $width, $height)
    $rect.Fill.Solid()
    $rect.Fill.ForeColor.RGB = $colCard
    $rect.Line.Visible = [Microsoft.Office.Core.MsoTriState]::msoTrue
    if ($isHighlight) {
        $rect.Line.ForeColor.RGB = $colCyan
        $rect.Line.Weight = 1.5
    } else {
        $rect.Line.ForeColor.RGB = $colBorder
        $rect.Line.Weight = 1
    }
    
    $tb = $slide.Shapes.AddTextbox(1, $left + 14, $top + 10, $width - 28, $height - 20)
    $tf = $tb.TextFrame
    $tf.WordWrap = [Microsoft.Office.Core.MsoTriState]::msoTrue
    $tf.MarginLeft = 0; $tf.MarginRight = 0; $tf.MarginTop = 0; $tf.MarginBottom = 0
    
    $tr = $tf.TextRange
    if ($headerText) {
        $tr.Text = "$headerText`r`n"
        $tr.Font.Name = "Segoe UI Semibold"
        $tr.Font.Size = 12
        $tr.Font.Bold = [Microsoft.Office.Core.MsoTriState]::msoTrue
        $tr.Font.Color.RGB = if ($isHighlight) { $colCyan } else { $colHighlight }
    }
    
    foreach ($item in $bulletItems) {
        $newPara = $tf.TextRange.InsertAfter("• $item`r`n")
        $newPara.Font.Name = "Segoe UI"
        $newPara.Font.Size = 9.5
        $newPara.Font.Bold = [Microsoft.Office.Core.MsoTriState]::msoFalse
        $newPara.Font.Color.RGB = $colBody
    }
}

function Set-Notes($slide, $notesText) {
    $slide.NotesPage.Shapes.Placeholders.Item(2).TextFrame.TextRange.Text = $notesText
}

Write-Host "Building 32 Slides..."

# -------------------------------------------------------------
# SLIDE 1: Title Slide
# -------------------------------------------------------------
$s1 = $pres.Slides.Add(1, 12)
$s1.FollowMasterBackground = [Microsoft.Office.Core.MsoTriState]::msoFalse
$s1.Background.Fill.Solid(); $s1.Background.Fill.ForeColor.RGB = $colBg
$topLine = $s1.Shapes.AddShape(1, 0, 0, 960, 6)
$topLine.Fill.Solid(); $topLine.Fill.ForeColor.RGB = $colCyan; $topLine.Line.Visible = [Microsoft.Office.Core.MsoTriState]::msoFalse

$subTop = $s1.Shapes.AddTextbox(1, 60, 90, 840, 25)
$subTop.TextFrame.TextRange.Text = "COMPREHENSIVE SCIENTIFIC REVIEW & PROPOSED PROJECT"
$subTop.TextFrame.TextRange.Font.Name = "Segoe UI"
$subTop.TextFrame.TextRange.Font.Size = 12
$subTop.TextFrame.TextRange.Font.Bold = [Microsoft.Office.Core.MsoTriState]::msoTrue
$subTop.TextFrame.TextRange.Font.Color.RGB = $colCyan

$mainTitle = $s1.Shapes.AddTextbox(1, 60, 125, 840, 130)
$mainTitle.TextFrame.WordWrap = [Microsoft.Office.Core.MsoTriState]::msoTrue
$mainTitle.TextFrame.TextRange.Text = "Pulsed Thermography, Deep Learning & Physics-Informed Neural Networks for Non-Destructive Testing"
$mainTitle.TextFrame.TextRange.Font.Name = "Segoe UI Semibold"
$mainTitle.TextFrame.TextRange.Font.Size = 26
$mainTitle.TextFrame.TextRange.Font.Bold = [Microsoft.Office.Core.MsoTriState]::msoTrue
$mainTitle.TextFrame.TextRange.Font.Color.RGB = $colWhite

$descBox = $s1.Shapes.AddTextbox(1, 60, 270, 840, 65)
$descBox.TextFrame.WordWrap = [Microsoft.Office.Core.MsoTriState]::msoTrue
$descBox.TextFrame.TextRange.Text = "A Rigorous Synthesis of Fundamental Heat Transfer Physics, Advanced Thermographic Processing (TSR, PPT, PCT, PLSR), Artificial Neural Networks, Recent Breakthroughs (2023–2026), and Architecture for an Autonomous Defect Characterization Platform"
$descBox.TextFrame.TextRange.Font.Name = "Segoe UI"
$descBox.TextFrame.TextRange.Font.Size = 11.5
$descBox.TextFrame.TextRange.Font.Color.RGB = $colSub

$metaBox = $s1.Shapes.AddTextbox(1, 60, 420, 840, 40)
$metaBox.TextFrame.TextRange.Text = "Proposed Project: Development of an Automated Pulsed Thermography Data Processing and Defect Characterization System Using Signal Processing and Physics-Informed Deep Learning"
$metaBox.TextFrame.TextRange.Font.Name = "Segoe UI Semibold"
$metaBox.TextFrame.TextRange.Font.Size = 11
$metaBox.TextFrame.TextRange.Font.Color.RGB = $colCyan
Set-Notes $s1 "Welcome to this comprehensive scientific master presentation. Today we explore the full spectrum of active pulsed thermography, traversing over three decades of seminal research, the mathematical formulation of thermal signal processing, deep neural networks, and modern physics-informed neural networks (PINNs) culminating in a fully automated software system design."

# -------------------------------------------------------------
# SLIDE 2: Roadmap & Executive Agenda
# -------------------------------------------------------------
$s2 = $pres.Slides.Add(2, 12)
Apply-SlideStyle $s2 "Executive Agenda" "Systematic Research Structure & Progression Flow"
Add-Card $s2 40 85 270 415 "Section I: Scientific Review" @(
    "14 Uploaded Repository Papers (1991–2019)",
    "Analytical 1D/3D thermal wave diffusion models",
    "Signal processing: TSR, PPT, PCT, PLSR, HOS",
    "Evolution of ANN classifiers & depth estimators",
    "FE numerical simulation & experimental validation"
)
Add-Card $s2 335 85 290 415 "Section II: Recent Advances & Comparison" @(
    "Independent survey of 2023–2026 breakthroughs",
    "Physics-Informed Neural Networks (PINNs) in PT",
    "Multi-modal attention architectures (PT-Fusion)",
    "Standardized public benchmark datasets (IRT-PVC)",
    "Comparative analysis & critical research gaps"
)
Add-Card $s2 650 85 270 415 "Section III: Proposed Project" @(
    "Automated data ingestion (MAT, TIFF, radiometric)",
    "Preprocessing & non-uniformity elimination",
    "Multi-modal feature fusion (TSR + PPT + PCT)",
    "Modular DL + PINN depth & sizing engine",
    "Validation metrics & 9-phase implementation roadmap"
) $true
Set-Notes $s2 "The presentation is organized in four main parts: Review of all 14 provided research papers, analysis of recent 2023 to 2026 developments, consolidated literature review with research gaps, and the complete architecture of our proposed automated processing system."

# -------------------------------------------------------------
# SLIDE 3: NDT Foundations & Active Thermography
# -------------------------------------------------------------
$s3 = $pres.Slides.Add(3, 12)
Apply-SlideStyle $s3 "NDT Fundamentals" "Non-Destructive Testing Principles & Active Infrared Modalities"
Add-Card $s3 40 85 270 415 "NDT Modalities Landscape" @(
    "Ultrasonic Testing (UT): High depth resolution, but requires coupling medium and point-by-point scanning.",
    "Radiography (X-ray): Deep volume inspection, but involves ionizing radiation, safety hazards, and bulky shielding.",
    "Eddy Current Testing (ET): Contactless on conductors, but limited skin depth and ineffective on thick composites.",
    "Thermography (IRT): Fast, contactless, full-field (m² per frame), safe, and highly sensitive to planar defects."
)
Add-Card $s3 335 85 290 415 "Active vs. Passive Thermography" @(
    "Passive Thermography: Monitors natural temperature gradients during operational stress (e.g. electrical hotspots, building heat leaks).",
    "Active Thermography: Deploys external thermal stimulation to establish controlled non-equilibrium heat flux.",
    "Internal Thermal Front: Heat diffuses into the specimen; subsurface boundaries impede diffusion, creating surface contrast.",
    "Testing Modes: Reflection (single-sided: flash and camera on same side) and Transmission (through-transmission for thin plates)."
)
Add-Card $s3 650 85 270 415 "Thermal Agitation Regimes" @(
    "Pulsed Thermography (PT): Instantaneous high-energy flash (2-15 ms, 2-10 kJ) launching broad thermal wave spectrum.",
    "Lock-in Thermography (LT): Periodic sinusoidal modulation; enables steady-state phase tracking at fixed depth.",
    "Pulsed Phase Thermography (PPT): Combines PT speed with LT phase immunity via Fourier frequency decomposition.",
    "Line-Scan Thermography (LST): Moving linear heater and camera scanning large composite structures continuously."
)
Set-Notes $s3 "Active thermography establishes controlled thermal transients. While ultrasonic and radiographic methods require coupling media or strict radiation shielding, optical pulsed thermography provides non-contact, rapid, large-area interrogation ideal for composite laminates and metallic skins."

# -------------------------------------------------------------
# SLIDE 4: Radiometric Laws & Camera Fundamentals
# -------------------------------------------------------------
$s4 = $pres.Slides.Add(4, 12)
Apply-SlideStyle $s4 "Infrared Physics" "Thermal Radiation Laws & Infrared Camera Operating Principles"
Add-Card $s4 40 85 270 415 "Planck's Law & Spectral Radiance" @(
    "Governs spectral blackbody radiance Ebλ(λ, T):",
    "Ebλ = (2πhc²) / [λ⁵ (exp(hc / λkT) - 1)]",
    "where h = 6.626e-34 J·s, c = 2.998e8 m/s, k = 1.381e-23 J/K.",
    "Establishes radiation distribution across wavelength (λ) and temperature (T).",
    "Dictates thermal emissions captured by MWIR (3-5 µm) and LWIR (8-14 µm) sensors."
)
Add-Card $s4 335 85 290 415 "Wien's & Stefan-Boltzmann Laws" @(
    "Wien's Displacement Law: λmax · T = 2898 µm·K",
    "At ambient (300 K), peak emission λmax ≈ 9.66 µm, lying squarely in the LWIR atmospheric transmission band.",
    "Stefan-Boltzmann Law: E = ε · σ · T⁴",
    "where σ = 5.67e-8 W/(m²·K⁴) and ε is surface emissivity.",
    "Demonstrates severe non-linear dependence of radiated flux on surface temperature and emissivity variations."
)
Add-Card $s4 650 85 270 415 "IR Camera Data Acquisition" @(
    "FPA Sensor Architectures: Cooled InSb (MWIR: high speed 100-500 Hz, low NETD ~20 mK) vs Uncooled VOx (LWIR: 25-60 Hz, NETD ~50 mK).",
    "Radiometric Calibration: Converts digitized digital counts (DL) into absolute surface temperature fields T(x, y, t).",
    "Emissivity & Reflection: High emissivity black coating (ε ≈ 0.98) applied to eliminate spurious specular background reflections.",
    "Data Cube: Yields 3D array S(x, y, t) representing spatial coordinates over cooling time."
)
Set-Notes $s4 "The fundamental radiometric laws dictate signal generation in IRT. Stefan-Boltzmann highlights the 4th-power dependence on temperature, while Wien's displacement demonstrates why LWIR detectors are optimal for room temperature defect imaging and cooled InSb detectors excel in high-speed transient capture."

# -------------------------------------------------------------
# SLIDE 5: Pulsed Thermography Working Principle
# -------------------------------------------------------------
$s5 = $pres.Slides.Add(5, 12)
Apply-SlideStyle $s5 "Thermography Principles" "Pulsed Thermography: Stimulation, Cooling & Contrast Evolution"
Add-Card $s5 40 85 270 415 "Thermal Pulse Stimulation" @(
    "Xenon Flash Discharge: 2-15 ms optical pulse delivering 2 to 10 kJ/m² to the specimen front surface.",
    "Instantaneous Surface Heating: Surface temperature jumps instantaneously by ΔT = Q / e(πτ)^0.5.",
    "Impulse Approximation: Because flash pulse duration (τ < 10 ms) is much shorter than observation cooling (1-60 s), excitation models as a Dirac delta δ(t).",
    "Internal Wave Launch: Absorbed heat creates an inward-propagating transient thermal wave."
)
Add-Card $s5 335 85 290 415 "Transient Cooling & Defect Interaction" @(
    "Sound Area Conduction: Heat diffuses unimpeded into the bulk material; surface cools uniformly following t^-0.5 decay.",
    "Subsurface Defect Barrier: Air voids, delaminations, or foreign inclusions present low thermal conductivity (k_air ≈ 0.026 W/mK).",
    "Thermal Wave Reflection: Impedance mismatch reflects heat back to the surface, creating localized surface hotspots.",
    "Temporal Contrast Window: Contrast emerges at onset time (t_onset), reaches peak (C_max) at t_max, and fades at t_blind due to lateral diffusion."
)
Add-Card $s5 650 85 270 415 "Material Thermophysical Properties" @(
    "Thermal Conductivity (k, W/m·K): Rate of conductive energy flow across temperature gradient.",
    "Specific Heat Capacity (Cp, J/kg·K): Energy required to raise unit mass by 1 K.",
    "Thermal Diffusivity (α = k / ρCp, m²/s): Speed of thermal wave propagation through the material.",
    "Thermal Effusivity (e = (kρCp)^0.5, W·s^0.5/m²·K): Material capacity to exchange thermal energy with surroundings."
)
Set-Notes $s5 "In pulsed thermography, the surface absorbs a brief flash, and heat flows into the interior. When the thermal front strikes a subsurface flaw—such as an air pocket or delamination—the thermal resistance impedes diffusion, causing heat to pool and reflect to the surface, creating a transient hotspot."

# -------------------------------------------------------------
# SLIDE 6: Governing Heat Equations: 1D vs 3D Heat Diffusion
# -------------------------------------------------------------
$s6 = $pres.Slides.Add(6, 12)
Apply-SlideStyle $s6 "Thermal Physics" "Mathematical Modeling: 1D vs 3D Diffusion & Finite Defect Theory"
Add-Card $s6 40 85 270 415 "1D Fourier Conduction Model" @(
    "1D Heat Diffusion Equation: ∂²T/∂z² = (1/α) · (∂T/∂t)",
    "Semi-Infinite Solid Dirac Delta Solution: T(0, t) = Q / (e·(πt)^0.5)",
    "Double Logarithmic Domain Formulation: ln(T(t)) = ln(Q/e) - 0.5·ln(πt)",
    "Key Insight: Defect-free surface temperature exhibits an exact linear slope of -0.5 on log-log coordinates regardless of material.",
    "Single Defect 1D Summation (Lau et al.): T(0,t) = (I0/(πρckt)^0.5) · [1 + 2∑ R^n exp(-n²L² / αt)]"
)
Add-Card $s6 335 85 290 415 "3D Heat Diffusion Formulation" @(
    "General Anisotropic 3D Equation:",
    "ρCp (∂T/∂t) = ∂/∂x(kx ∂T/∂x) + ∂/∂y(ky ∂T/∂y) + ∂/∂z(kz ∂T/∂z) + Q_int",
    "CFRP Anisotropy: Fiber longitudinal conductivity (kx, ky ≈ 7 W/mK) is 9x higher than through-thickness (kz ≈ 0.8 W/mK).",
    "Boundary Conditions:",
    "- Front (z=0): -k ∂T/∂z = Q·δ(t) - h(T-Tamb) - εσ(T⁴ - Tamb⁴)",
    "- Rear (z=L): Adiabatic insulation (-k ∂T/∂z = 0) or convection."
)
Add-Card $s6 650 85 270 415 "Breakdown of 1D Assumption" @(
    "Finite Defect Theory (Lau et al. 1991): Real defects are 3D apertures; 3D edge diffraction causes lateral diffusion.",
    "Size-Dependent Peak Time: In 1D, t_max depends only on depth L (t_max ≈ L²/α). In reality, smaller defects peak earlier due to lateral heat leakage around edges!",
    "Image Shrinkage (Saintey & Almond): FWHM of defect thermal image shrinks over time as edge diffusion washes out contrast.",
    "Requirement: High-fidelity quantitative characterization requires 3D modeling or physics-informed inversion."
)
Set-Notes $s6 "The 1D Fourier model provides the famous -0.5 slope in log-log space that underpins TSR. However, real defects are 3D. Heat diffuses laterally around defect borders, which causes smaller defects to peak earlier than large ones at the same depth, invalidating simple 1D depth inversion."

# -------------------------------------------------------------
# SLIDE 7: Thermal Data Structure & Preprocessing Pipeline
# -------------------------------------------------------------
$s7 = $pres.Slides.Add(7, 12)
Apply-SlideStyle $s7 "Signal Processing" "Spatiotemporal Data Cube & Preprocessing Architecture"
Add-Card $s7 40 85 270 415 "Spatiotemporal Data Structure" @(
    "Raw Data Cube: 3D array S(Nx, Ny, Nt) where Nx, Ny are spatial pixels (e.g., 320x240) and Nt is frame sequence (e.g. 100-2000 frames).",
    "Pixel Thermal Vector: Each pixel (x, y) traces a discrete time evolution vector T_xy(t_k).",
    "Storage Demands: 16-bit radiometric sequences often exceed 100 MB to 2 GB per single flash inspection.",
    "2D Unfolding: Flattening 3D cube into 2D raster matrix X (Nt × (Nx·Ny)) where rows are frames and columns are pixel histories."
)
Add-Card $s7 335 85 290 415 "Experimental Noise Sources" @(
    "Non-Uniform Flash Heating: Xenon tube geometry creates Gaussian/parabolic energy distribution, masking edge defects.",
    "Surface Emissivity Variations: Scratches, writing, and fiber weave produce localized radiant emissivity discrepancies.",
    "Temporal Camera Noise: High-frequency detector shot noise and focal plane array thermal drift.",
    "Environmental Reflections: Narcissus effect, operator IR reflections, and ambient temperature fluctuation."
)
Add-Card $s7 650 85 270 415 "Core Contrast Algorithms" @(
    "Absolute Contrast: ΔT(t) = T_defect(t) - T_sound(t)",
    "Running Contrast: Cr(t) = ΔT(t) / T_sound(t)",
    "Normalized Contrast: Cn(t) = [Td(t)/Td(t_ref)] - [Ts(t)/Ts(t_ref)] (eliminates non-uniform heating multipliers).",
    "Differential Absolute Contrast (DAC): Replaces human sound area selection with 1D ideal semi-infinite computation before t_onset.",
    "Denoising: Savitzky-Golay polynomial smoothing, median spatial filtering, and 3σ outlier truncation."
)
Set-Notes $s7 "Raw thermography data forms a 3D spatiotemporal cube. Contaminations from non-uniform flash illumination, surface optical variations, and detector noise make raw images unusable for direct thresholding, necessitating contrast computation and advanced signal processing."

# -------------------------------------------------------------
# SLIDE 8: Paper 1 - Lau, Almond & Milne (1991)
# -------------------------------------------------------------
$s8 = $pres.Slides.Add(8, 12)
Apply-SlideStyle $s8 "Paper 1 Analysis (1991)" "A Quantitative Analysis of Pulsed Video Thermography"
Add-Card $s8 40 85 270 415 "Bibliographic Details & Objective" @(
    "Authors: S. K. Lau, D. P. Almond, and J. M. Milne",
    "Publication: NDT&E International, Vol. 24, No. 4, Aug 1991, pp. 195-202",
    "DOI: 10.1016/0963-8695(91)040195-08",
    "Specimen: Mild steel test-piece (150×50×13 mm) with etched circular air defects (dia: 0.5 to 10 mm) at uniform depth z = 0.7 mm.",
    "Objective: Assess defect imaging capabilities of pulsed video thermography (PVT) and model finite defect spatial-temporal response."
)
Add-Card $s8 335 85 290 415 "Methodology & Mathematics" @(
    "Setup: Dual xenon flash-tubes (2 J/cm², 6 ms pulse) with synchronized Rank Taylor Hobson TICM IIB thermal imager (50 Hz).",
    "Huygens' Thermal Wave Construction: Models circular air crack (radius a at depth z) as secondary spherical wave emitter.",
    "Frequency Domain: T(x, ω) = [1 + (2σ/π) exp(-σz) ∫∫ exp(-σR)/R r dr dθ] · (I0/kσ)",
    "Time Domain Laplace Inversion: T(x=0, t) = (I0/(πρckt)^0.5) · [exp(-z²/αt) - exp(-(z + (a² + z²)^0.5)² / 4αt)]",
    "Sound Area Validation: Measured power law slope of -0.55 ± 0.02, closely matching theoretical -0.50."
)
Add-Card $s8 650 85 270 415 "Key Findings, Value & Limits" @(
    "Breakdown of 1D Theory: Demonstrated that peak contrast times vary drastically with defect size for identical depth (0.7 mm).",
    "Peak Slope Scaling: Maximum thermal contrast time gradient (dT/dt)_max scales monotonically with defect depth independent of size.",
    "Resolution Limit: Detects down to 2 mm diameter at 0.7 mm depth; 0.5 mm and 1.0 mm defects were not resolved.",
    "Limitations: First-order model neglects multiple surface-defect reverberations and lateral heat loss at defect edges.",
    "NDT Contribution: Laid scientific bedrock proving 1D peak time is invalid for finite defects; introduced rising slope for depth."
)
Set-Notes $s8 "Lau, Almond, and Milne (1991) delivered the foundational experiment proving that 1D heat diffusion theory fails to predict peak contrast times for finite 3D defects. They showed that peak contrast time shifts with defect size, but the initial rising temperature gradient is size-independent and directly tracks depth."

# -------------------------------------------------------------
# SLIDE 9: Paper 2 - Madruga et al. (2010)
# -------------------------------------------------------------
$s9 = $pres.Slides.Add(9, 12)
Apply-SlideStyle $s9 "Paper 2 Analysis (2010)" "Infrared Thermography Processing Based on Higher-Order Statistics"
Add-Card $s9 40 85 270 415 "Bibliographic Details & Objective" @(
    "Authors: F. J. Madruga, C. Ibarra-Castanedo, O. M. Conde, J. M. López-Higuera, X. Maldague",
    "Publication: NDT&E International, Vol. 43, No. 8, Dec 2010, pp. 661-666",
    "DOI: 10.1016/j.ndteint.2010.07.002",
    "Specimen: CFRP plate (300×300×2 mm, 10 plies) with 25 Teflon inserts (3, 5, 7, 10, 15 mm; depths 0.2 to 1.0 mm).",
    "Objective: Apply higher-order statistical (HOS) central moments to compress entire PT sequence into a single high-contrast image."
)
Add-Card $s9 335 85 290 415 "Methodology & Formulations" @(
    "Setup: Reflection mode, two 6.4 kJ photographic flashes (5 ms), 157 Hz IR camera (1800 cooling frames analyzed).",
    "Standardized Central Moment (Order I): M_I = E[(X - μ)^I] / σ^I",
    "3rd Moment (Skewness, I=3): Quantifies asymmetry of surface cooling histogram; sound areas are highly right-skewed.",
    "4th Moment (Kurtosis, I=4): Quantifies distribution peakedness (leptokurtic behavior); sound areas have higher kurtosis.",
    "5th Central Moment (FCM, I=5): Highly sensitive to outliers; highlights longitudinal carbon fiber weave anisotropy.",
    "Signal-to-Noise: SNR1 = 20 log10(|S_avg - N_avg| / σ_noise)."
)
Add-Card $s9 650 85 270 415 "Key Findings, Value & Limits" @(
    "Compression Power: Compresses 1800 temporal frames into 1 single 2D statistical representation.",
    "Detection Rate: Successfully detected 23 of 25 defects in a single skewness image; only deepest 3mm defect missed.",
    "Quantitative SNR: Skewness achieved 20.67 dB (0.2 mm depth) down to 5.56 dB (1.0 mm depth).",
    "Kurtosis Behavior: Yielded highest SNR (21.60 dB) for shallow defects; less affected by deep defects.",
    "Limitations: 1D statistical reduction discards temporal inflection points required for precise depth inversion.",
    "NDT Contribution: Highly effective autonomous pre-filter reducing massive IR video sequences for automated detectors."
)
Set-Notes $s9 "Madruga et al. (2010) introduced temporal Higher-Order Statistics (HOS). By computing skewness, kurtosis, and the 5th moment on the pixel temperature cooling histogram, 1,800 frames are compressed into a single image where 92% of defects are instantly visible with exceptional signal-to-noise ratio."

# -------------------------------------------------------------
# SLIDE 10: Paper 3 - Shepard et al. (2003)
# -------------------------------------------------------------
$s10 = $pres.Slides.Add(10, 12)
Apply-SlideStyle $s10 "Paper 3 Analysis (2003)" "Reconstruction & Enhancement of Active Thermographic Image Sequences"
Add-Card $s10 40 85 270 415 "Bibliographic Details & Objective" @(
    "Authors: Steven M. Shepard, James R. Lhota, Bruce A. Rubadeux, David Wang, Tasdiq Ahmed",
    "Publication: Optical Engineering, Vol. 42, No. 5, May 2003, pp. 1337-1342",
    "DOI: 10.1117/1.1566969",
    "Specimens: Steel plate with flat-bottom holes (depths: 1.27 to 5.08 mm); 0.25-in. graphite-epoxy panel with Teflon inserts.",
    "Objective: Establish the patented Thermographic Signal Reconstruction (TSR) algorithm to eliminate noise and compute derivatives."
)
Add-Card $s10 335 85 290 415 "Methodology & Mathematics" @(
    "Log-Log Transformation: ln(T(t)) = ln(Q/e) - 0.5 ln(πt). Defect-free areas follow linear line with slope = -0.5.",
    "Polynomial Fit: ln[T(t)] = ∑_{n=0}^N a_n [ln(t)]^n (typically N = 4 to 6th order).",
    "Low-Pass Filtering Action: Low-order expansion filters out high-frequency temporal camera noise while retaining heat diffusion physics.",
    "Analytic Time Differentiation: d(ln T)/d(ln t) = ∑_{n=1}^N n·a_n [ln(t)]^{n-1}",
    "Second Derivative: d²(ln T)/d(ln t)² peaks at the inflection point, occurring significantly earlier than conventional contrast peak."
)
Add-Card $s10 650 85 270 415 "Key Findings, Value & Limits" @(
    "Diffusion Blurring Reduction: Derivative peaks emerge at early times before lateral diffusion blurs defect boundaries.",
    "Dynamic Range Enhancement: Steel hole dynamic range jumped from ~100 raw camera counts to >15,000 in TSR 1st derivative.",
    "Massive Compression: 500 frames of 320×240 16-bit video (78.8 MB) compressed to polynomial coefficients (<5 MB).",
    "Subsurface Sensitivity: Polymer inserts in graphite epoxy undetectable in raw data were sharply resolved in 2nd derivative.",
    "Limitations: Assumes 1D diffusion baseline; polynomial ringing can occur if expansion order is too high or timing truncated.",
    "NDT Contribution: Gold standard industrial thermography processing method across aerospace worldwide."
)
Set-Notes $s10 "Shepard et al.'s 2003 paper is arguably the most cited milestone in thermographic signal processing: Thermographic Signal Reconstruction (TSR). By fitting cooling data with low-order polynomials in the logarithmic domain, noise is stripped, 1st and 2nd derivatives are analytically calculated without noise amplification, and blurring is drastically reduced."

# Save updated presentation
$pres.SaveAs($outputPptx)
$pres.Close()
$ppt.Quit()
[System.Runtime.Interopservices.Marshal]::ReleaseComObject($pres) | Out-Null
[System.Runtime.Interopservices.Marshal]::ReleaseComObject($ppt) | Out-Null
[System.GC]::Collect()
[System.GC]::WaitForPendingFinalizers()

Write-Host "Slides 1 to 10 completed."
