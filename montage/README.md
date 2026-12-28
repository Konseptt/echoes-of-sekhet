# Cap montage (Easycap AP-32-X2)

Source files from the cap USB. The two PDFs and the readme are vendor files and are not in the public repo:

- `AP-32-X2.bvef` - electrode names, physical channel numbers 1-32, theta/phi
- `AP-32-X2.pdf` - layout map
- `BVEF_ReadMe_4-13.txt` - Recorder import notes (MR/BrainAmp sampling in that readme is **not** for this actiCHamp study)
- `actiCHamp 160Ch guided Standard.pdf` - general guided layout reference only; this experiment uses the 32-channel AP-32-X2 order
- `actichamp_ap32_500hz.json` - BrainVision LSL Connector settings: 500 Hz, AP-32-X2 channel names

## BrainVision Recorder

1. Create/edit an actiCHamp workspace.
2. Use **Electrode Position File** and select `AP-32-X2.bvef`.
3. **Import amplifier channel table** so names and physical numbers match the cap.
4. Check impedances in Recorder impedance mode (that is the contact status UI). This repo only checks LSL labels and live amplitudes.

## Software

`scripts/ap32_montage.py` loads the BVEF. `check_electrodes.py` and the live viewer use that order. When LSL channel labels are present, they are compared to the BVEF.
