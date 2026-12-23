"""get-qldpc (`get_qldpc`): Fault-Tolerant QLDPC Encoding Circuit & Decoder Co-Design."""

from .codes import (
    AVAILABLE_PRESETS,
    CSSCode,
    build_bivariate_bicycle_code,
    build_generalized_bicycle_code,
    build_hypergraph_product_code,
)
from .codesign import CoDesignConfig, CoDesignResult, JointCircuitDecoderOptimizer
from .decoder import (
    CoDesignedQLDPCDecoder,
    DecoderConfig,
    make_baseline_bplsd_config,
    make_baseline_bposd_config,
    make_codesigned_relay_lsd_config,
)
from .dem_analysis import DEMHypergraph, DEMTopologicalReport, analyze_dem_topology
from .encoding import (
    NoiseModelConfig,
    SyndromeSchedule,
    compile_coherent_verified_circuit,
    compile_projective_encoding_circuit,
    synthesize_coherent_encoder,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "AVAILABLE_PRESETS",
    "CSSCode",
    "build_bivariate_bicycle_code",
    "build_generalized_bicycle_code",
    "build_hypergraph_product_code",
    "NoiseModelConfig",
    "SyndromeSchedule",
    "compile_projective_encoding_circuit",
    "compile_coherent_verified_circuit",
    "synthesize_coherent_encoder",
    "DEMHypergraph",
    "DEMTopologicalReport",
    "analyze_dem_topology",
    "DecoderConfig",
    "CoDesignedQLDPCDecoder",
    "make_baseline_bposd_config",
    "make_baseline_bplsd_config",
    "make_codesigned_relay_lsd_config",
    "CoDesignConfig",
    "CoDesignResult",
    "JointCircuitDecoderOptimizer",
]
