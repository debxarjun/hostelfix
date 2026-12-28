# Defect model files

No model weights are included or implied. Put a compatible ONNX model on persistent private storage and set `HOSTELFIX_MODEL_PATH` and `HOSTELFIX_MODEL_CONFIG` to its paths. A compatible configuration example is in `hostelfix-model.example.json`.

The application runs only real ONNX outputs. Missing weights or invalid configuration produce an unavailable/error report with manual-review guidance. Keep downloaded weights out of Git unless their licence and redistribution terms have been checked.

