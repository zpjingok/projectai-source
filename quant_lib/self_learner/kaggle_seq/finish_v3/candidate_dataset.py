"""Current candidate loader: same v2 numeric behavior with explicit model/loss boundary.

Only input + visible may enter the encoder. target + target_mask are loss-only;
never feed target_mask or hidden-region original valid_bits to the model.
Visible-input perturbation invariance is tolerance-based (~2.9e-11 observed in
independent review), NOT a bitwise identity or inability to statistically predict.
"""
from ..finish_v2.candidate_dataset import read_window,training_view
