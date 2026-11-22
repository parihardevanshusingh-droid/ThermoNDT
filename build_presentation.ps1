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

# Helper to apply background
function Apply-SlideStyle($slide, $categoryTag, $slideTitle) {
    # Background
    $slide.FollowMasterBackground = [Microsoft.Office.Core.MsoTriState]::msoFalse
    $slide.Background.Fill.Solid()
    $slide.Background.Fill.ForeColor.RGB = $colBg
    
    # Top Accent Line
    $topLine = $slide.Shapes.AddShape(1, 0, 0, 960, 4) # msoShapeRectangle = 1
    $topLine.Fill.Solid()
    $topLine.Fill.ForeColor.RGB = $colCyan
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
        $titleBox.TextFrame.TextRange.Font.Size = 20
        $titleBox.TextFrame.TextRange.Font.Color.RGB = $colWhite
        $titleBox.TextFrame.MarginLeft = 0; $titleBox.TextFrame.MarginTop = 0
    }
}

# Helper to create a card container
function Add-Card($slide, $left, $top, $width, $height, $headerText, $bulletItems, $isHighlight = $false) {
    $rect = $slide.Shapes.AddShape(1, $left, $top, $width, $height)
    $rect.Fill.Solid()
    $rect.Fill.ForeColor.RGB = $colCard
    if ($isHighlight) {
        $rect.Line.Visible = [Microsoft.Office.Core.MsoTriState]::msoTrue
        $rect.Line.ForeColor.RGB = $colCyan
        $rect.Line.Weight = 1.5
    } else {
        $rect.Line.Visible = [Microsoft.Office.Core.MsoTriState]::msoTrue
        $rect.Line.ForeColor.RGB = [System.Drawing.ColorTranslator]::ToOle([System.Drawing.Color]::FromArgb(35, 50, 85))
        $rect.Line.Weight = 1
    }
    
    $tb = $slide.Shapes.AddTextbox(1, $left + 15, $top + 12, $width - 30, $height - 24)
    $tf = $tb.TextFrame
    $tf.WordWrap = [Microsoft.Office.Core.MsoTriState]::msoTrue
    $tf.MarginLeft = 0; $tf.MarginRight = 0; $tf.MarginTop = 0; $tf.MarginBottom = 0
    
    $tr = $tf.TextRange
    if ($headerText) {
        $tr.Text = "$headerText`r`n"
        $tr.Font.Name = "Segoe UI Semibold"
        $tr.Font.Size = 13
        $tr.Font.Bold = [Microsoft.Office.Core.MsoTriState]::msoTrue
        $tr.Font.Color.RGB = if ($isHighlight) { $colCyan } else { $colWhite }
    }
    
    foreach ($item in $bulletItems) {
        $newPara = $tf.TextRange.InsertAfter("• $item`r`n")
        $newPara.Font.Name = "Segoe UI"
        $newPara.Font.Size = 10.5
        $newPara.Font.Bold = [Microsoft.Office.Core.MsoTriState]::msoFalse
        $newPara.Font.Color.RGB = $colBody
    }
}

# Helper to set speaker notes
function Set-Notes($slide, $notesText) {
    $slide.NotesPage.Shapes.Placeholders.Item(2).TextFrame.TextRange.Text = $notesText
}

Write-Host "Creating slides..."

# ==========================================
# SLIDE 1: TITLE SLIDE
# ==========================================
$s1 = $pres.Slides.Add(1, 12) # ppLayoutBlank = 12
$s1.FollowMasterBackground = [Microsoft.Office.Core.MsoTriState]::msoFalse
$s1.Background.Fill.Solid()
$s1.Background.Fill.ForeColor.RGB = $colBg

$topLine = $s1.Shapes.AddShape(1, 0, 0, 960, 6)
$topLine.Fill.Solid(); $topLine.Fill.ForeColor.RGB = $colCyan; $topLine.Line.Visible = [Microsoft.Office.Core.MsoTriState]::msoFalse

$subTop = $s1.Shapes.AddTextbox(1, 60, 100, 840, 30)
$subTop.TextFrame.TextRange.Text = "COMPREHENSIVE SCIENTIFIC REVIEW & PROJECT PROPOSAL"
$subTop.TextFrame.TextRange.Font.Name = "Segoe UI"
$subTop.TextFrame.TextRange.Font.Size = 12
$subTop.TextFrame.TextRange.Font.Bold = [Microsoft.Office.Core.MsoTriState]::msoTrue
$subTop.TextFrame.TextRange.Font.Color.RGB = $colCyan

$mainTitle = $s1.Shapes.AddTextbox(1, 60, 135, 840, 130)
$mainTitle.TextFrame.WordWrap = [Microsoft.Office.Core.MsoTriState]::msoTrue
$mainTitle.TextFrame.TextRange.Text = "Pulsed Thermography, Deep Learning & Physics-Informed Neural Networks for Nondestructive Testing"
$mainTitle.TextFrame.TextRange.Font.Name = "Segoe UI Semibold"
$mainTitle.TextFrame.TextRange.Font.Size = 27
$mainTitle.TextFrame.TextRange.Font.Bold = [Microsoft.Office.Core.MsoTriState]::msoTrue
$mainTitle.TextFrame.TextRange.Font.Color.RGB = $colWhite

$descBox = $s1.Shapes.AddTextbox(1, 60, 275, 840, 60)
$descBox.TextFrame.WordWrap = [Microsoft.Office.Core.MsoTriState]::msoTrue
$descBox.TextFrame.TextRange.Text = "Rigorous Literature Review (1991–2025), Analytical Heat Conduction Models, Thermographic Signal Processing (TSR, PPT, PCT, PLSR), Machine Learning Inversion, Physics-Informed Deep Learning (PINNs), and Architecture for an Automated Inspection System"
$descBox.TextFrame.TextRange.Font.Name = "Segoe UI"
$descBox.TextFrame.TextRange.Font.Size = 12
$descBox.TextFrame.TextRange.Font.Color.RGB = $colSub

$metaBox = $s1.Shapes.AddTextbox(1, 60, 420, 840, 40)
$metaBox.TextFrame.TextRange.Text = "Proposed Project: Development of an Automated Pulsed Thermography Data Processing and Defect Characterization System Using Signal Processing and Physics-Informed Deep Learning"
$metaBox.TextFrame.TextRange.Font.Name = "Segoe UI Semibold"
$metaBox.TextFrame.TextRange.Font.Size = 11
$metaBox.TextFrame.TextRange.Font.Color.RGB = $colCyan

Set-Notes $s1 "Good morning/afternoon colleagues. Welcome to this comprehensive research seminar on Active Pulsed Thermography, Advanced Thermographic Signal Processing, Deep Learning, and Physics-Informed Neural Networks for Non-Destructive Testing. Today's review bridges 35 years of thermal NDE innovations, analyzing 14 uploaded benchmark papers, newly published 2023-2025 breakthroughs, and concludes with a complete architecture for an automated inspection system."

Write-Host "Slide 1 built."

# ==========================================
# SLIDE 2: ROADMAP
# ==========================================
$s2 = $pres.Slides.Add(2, 12)
Apply-SlideStyle $s2 "Executive Overview" "Presentation Architecture & Systematic Research Flow"
Add-Card $s2 40 85 270 410 "Part I: Literature Foundation" @(
    "Critical analysis of 14 uploaded papers (1991–2019)",
    "Pioneering 1D/3D thermal diffusion formulations",
    "Evolution from analog video to 16-bit FPA radiometry",
    "Thermographic Signal Reconstruction (TSR) & derivatives",
    "Multivariate decomposition: PCT, PCA, and PLSR",
    "Early ANN classifiers and depth regression models"
)
Add-Card $s2 335 85 290 410 "Part II: Recent Breakthroughs" @(
    "Exploration of 2023–2025 state-of-the-art literature",
    "Physics-Informed Neural Networks (PINNs) in PT",
    "Unsupervised background reconstruction via Fourier PDE",
    "Simultaneous defect detection & thermal diffusivity evaluation",
    "Multi-modal attention fusion networks (PT-Fusion)",
    "Standardized public benchmark datasets (IRT-PVC)"
)
Add-Card $s2 650 85 270 410 "Part III: Proposed Project" @(
    "End-to-end automated software architecture",
    "Direct ingestion of camera MAT arrays and sequences",
    "Preprocessing, non-uniformity removal & calibration",
    "TSR + PPT + PCT multi-modal feature extraction",
    "PINN-guided depth, area & characterization pipeline",
    "Validation metrics & 9-phase implementation roadmap"
) $true

Set-Notes $s2 "The presentation follows a rigorous four-stage trajectory: First, an exhaustive review of all provided papers from the repository; second, an independent synthesis of newly published 2023 to 2025 research in PINNs and multi-modal transformers; third, consolidated comparative evaluations and identified research gaps; and finally, our proposed automated pulsed thermography data processing system."

Write-Host "Slide 2 built."

# Save baseline presentation
$pres.SaveAs($outputPptx)
$pres.Close()
$ppt.Quit()
[System.Runtime.Interopservices.Marshal]::ReleaseComObject($pres) | Out-Null
[System.Runtime.Interopservices.Marshal]::ReleaseComObject($ppt) | Out-Null
[System.GC]::Collect()
[System.GC]::WaitForPendingFinalizers()

Write-Host "Successfully initialized presentation at $outputPptx"
