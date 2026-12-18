"""Lightweight multi-label structural defect CNN, written from scratch.

Architecture (default, 128 x 128 x 3 input):

    stage 1: Conv3x3 3->16,   BN, ReLU, MaxPool2  -> 64 x 64 x 16
    stage 2: Conv3x3 16->32,  BN, ReLU, MaxPool2  -> 32 x 32 x 32
    stage 3: Conv3x3 32->64,  BN, ReLU, MaxPool2  -> 16 x 16 x 64
    stage 4: Conv3x3 64->128, BN, ReLU            -> 16 x 16 x 128
    GlobalAveragePool -> Dropout -> Linear(128, K)  (K logits, one per class)

The network outputs raw logits. Use BCEWithLogitsLoss for training and a sigmoid only
for reporting uncalibrated per-class scores. Sigmoid outputs are NOT calibrated
probabilities of defect or of structural failure.
"""

from __future__ import annotations

import torch
import torch.nn as nn

DEFAULT_CHANNELS = (16, 32, 64, 128)


class ConvStage(nn.Module):
    """Conv3x3 -> BatchNorm -> ReLU, optionally followed by 2x2 max pooling."""

    def __init__(self, in_channels: int, out_channels: int, pool: bool) -> None:
        super().__init__()
        layers: list[nn.Module] = [
            nn.Conv2d(in_channels, out_channels, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
        ]
        if pool:
            layers.append(nn.MaxPool2d(kernel_size=2))
        self.block = nn.Sequential(*layers)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.block(x)


class DefectCNN(nn.Module):
    """Four-stage custom CNN for multi-label visible-defect classification."""

    def __init__(
        self,
        num_classes: int,
        resolution: int = 128,
        in_channels: int = 3,
        channels: tuple[int, ...] = DEFAULT_CHANNELS,
        dropout: float = 0.3,
    ) -> None:
        super().__init__()
        if num_classes < 1:
            raise ValueError(f"num_classes must be >= 1, got {num_classes}")
        if len(channels) != 4:
            raise ValueError(f"exactly four convolutional stages are specified, got {len(channels)}")
        pooled_stages = len(channels) - 1
        if resolution % (2 ** pooled_stages) != 0:
            raise ValueError(
                f"resolution {resolution} must be divisible by {2 ** pooled_stages} "
                f"for {pooled_stages} pooling stages"
            )
        if not 0.0 <= dropout < 1.0:
            raise ValueError(f"dropout must be in [0, 1), got {dropout}")

        self.num_classes = num_classes
        self.resolution = resolution
        self.in_channels = in_channels
        self.channels = tuple(channels)

        stages: list[nn.Module] = []
        c_in = in_channels
        for index, c_out in enumerate(channels):
            pool = index < pooled_stages
            stages.append(ConvStage(c_in, c_out, pool=pool))
            c_in = c_out
        self.features = nn.Sequential(*stages)
        self.global_pool = nn.AdaptiveAvgPool2d(1)
        self.dropout = nn.Dropout(p=dropout)
        self.classifier = nn.Linear(c_in, num_classes)

        for module in self.modules():
            if isinstance(module, nn.Conv2d):
                nn.init.kaiming_normal_(module.weight, mode="fan_out", nonlinearity="relu")
            elif isinstance(module, nn.BatchNorm2d):
                nn.init.ones_(module.weight)
                nn.init.zeros_(module.bias)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.dim() != 4:
            raise ValueError(f"expected a 4-D tensor (B, C, H, W), got {tuple(x.shape)}")
        if x.shape[1] != self.in_channels:
            raise ValueError(f"expected {self.in_channels} input channels, got {x.shape[1]}")
        h = self.features(x)
        h = self.global_pool(h).flatten(1)
        return self.classifier(self.dropout(h))


def count_parameters(model: nn.Module) -> int:
    """Number of trainable parameters."""
    return sum(p.numel() for p in model.parameters() if p.requires_grad)
