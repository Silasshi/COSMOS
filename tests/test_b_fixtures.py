"""Canned scene-design payloads: one internally consistent rainbow scene
that passes every mechanical validator and design check. Tests mutate copies
to exercise individual failures."""

from __future__ import annotations

import copy

PAIR_ROW = {
    "phen_id": "p001",
    "phenomenon": "Rainbow",
    "discipline": "physics",
    "defining_feature": "an arc of spectral colours",
    "variable": "wavelength",
    "variable_quote": "The amount by which light is refracted depends upon its wavelength.",
    "source_url": "https://en.wikipedia.org/wiki/Rainbow",
}

PAGE_TEXT = (
    "A rainbow is a multicoloured circular arc. "
    "The amount by which light is refracted depends upon its wavelength. "
    "Red light is refracted less than violet light."
)

FORMALIZATION = {
    "verdict": "formalized",
    "y": {
        "statement": "The refractive index of water for each color of light.",
        "phrase": "the refractive index of water",
    },
    "x": {
        "statement": "The wavelength of the light passing through each droplet.",
        "phrase": "the wavelength of light",
    },
    "f": {
        "statement": "The refractive index of water falls as the wavelength grows.",
        "shape": "monotonic-decreasing",
        "support": {"grounded": True, "quote": "Red light is refracted less than violet light."},
    },
    "law_name": "dispersion of light",
}

READING = {
    "verdict": "readable",
    "target_observation": "radial order of the color bands across the arc",
    "instances": "single",
    "cases": [
        {
            "value": "short wavelength (violet light)",
            "identification": "self-evident",
            "how": "A band's color is its wavelength; violet is the short-wavelength end of the visible range.",
        },
        {
            "value": "middle wavelength (green light)",
            "identification": "self-evident",
            "how": "Green lies in the middle of the visible range.",
        },
        {
            "value": "long wavelength (red light)",
            "identification": "self-evident",
            "how": "Red is the long-wavelength end of the visible range.",
        },
    ],
    "fixed_conditions": [
        "Sunlight illuminates a curtain of falling rain droplets.",
        "The observer stands with the sun directly behind them.",
    ],
    "observation_protocol": (
        "Read the radial order of the color bands from the outer edge of the arc to the inner edge."
    ),
    "original_image_requirements": [
        "A primary rainbow arc with distinct color bands.",
        "Sunlit rain with the sun behind the camera.",
        "Enough of the arc to read the band order from the outer edge to the inner edge.",
    ],
    "frame_variables": [
        {
            "name": "elevation of the arc segment above the horizon",
            "variation": "Low near the left foot of the arc, middling on the flank, high at the apex.",
            "independence": "Every color band spans every elevation, so elevation is not locked to wavelength.",
        },
    ],
    "context": [
        {"category": "scene-condition", "text": "A rain shower is lit by direct sunlight."},
        {
            "category": "variable-identity",
            "text": "Each band of the arc is light of one wavelength; red is the longest wavelength shown and violet the shortest.",
        },
        {
            "category": "observation-protocol",
            "text": "Read the radial order of the color bands across the arc.",
        },
    ],
    "scene_invariants": [
        "the sky and landscape background",
        "the position and span of the arc in the frame",
    ],
}

MODIFICATION = {
    "class": "relation",
    "rationale": "The response relation is the natural slot to query for dispersion.",
    "hypotheses": [
        {
            "statement": "The refractive index of water decreases as the wavelength of light increases.",
            "is_real": True,
            "status": "live",
            "slot_phrase": "decreasing response",
            "shape": "monotonic-decreasing",
        },
        {
            "statement": "The refractive index of water increases as the wavelength of light increases.",
            "is_real": False,
            "status": "live",
            "slot_phrase": "increasing response",
            "shape": "monotonic-increasing",
        },
        {
            "statement": "The refractive index of water takes a single value at every wavelength of light.",
            "is_real": False,
            "status": "dead",
            "slot_phrase": "constant response",
            "shape": "constant",
        },
        {
            "statement": "The refractive index of water peaks at one wavelength in the middle of the visible range.",
            "is_real": False,
            "status": "dead",
            "slot_phrase": "single-peak response",
            "shape": "single-peak",
        },
    ],
}

REASONING = {
    "traces": [
        {
            "seat": 1,
            "steps": [
                "Sunlight enters each spherical droplet and refracts at the surface.",
                "Each color refracts at an angle set by its refractive index.",
                "Short wavelengths exit at a steep angle and long wavelengths at a shallow angle.",
            ],
            "pivot_step": None,
            "terminal_state": "The red band lies on the outside of the arc and the violet band lies on the inside.",
        },
        {
            "seat": 2,
            "steps": [
                "Sunlight enters each spherical droplet and refracts at the surface.",
                "The governing law reverses the ordering of refractive index across wavelengths.",
                "Long wavelengths exit at a steep angle and short wavelengths at a shallow angle.",
            ],
            "pivot_step": 2,
            "terminal_state": "The violet band lies on the outside of the arc and the red band lies on the inside.",
        },
        {
            "seat": 3,
            "steps": [
                "Sunlight enters each spherical droplet and refracts at the surface.",
                "The governing law assigns every wavelength one refractive index.",
                "All colors exit at a single angle.",
            ],
            "pivot_step": 2,
            "terminal_state": "The arc is a single white band with no color separation.",
        },
        {
            "seat": 4,
            "steps": [
                "Sunlight enters each spherical droplet and refracts at the surface.",
                "The governing law peaks at a middle wavelength.",
                "Green light exits at the extreme angle.",
            ],
            "pivot_step": 2,
            "terminal_state": "The green band lies at the outer edge of the arc with red and violet bands together toward the inside.",
        },
    ],
}

SEPARABILITY_MATRIX = [
    {"a": 1, "b": 2, "separable": True, "basis": "red-outside versus violet-outside ordering"},
    {"a": 1, "b": 3, "separable": True, "basis": "colored bands versus a single white band"},
    {"a": 1, "b": 4, "separable": True, "basis": "red outermost versus green outermost"},
    {"a": 2, "b": 3, "separable": True, "basis": "colored bands versus a single white band"},
    {"a": 2, "b": 4, "separable": True, "basis": "violet outermost versus green outermost"},
    {"a": 3, "b": 4, "separable": True, "basis": "white band versus green-edged colored arc"},
]

REVIEW_ADMIT = {
    "objects": {
        key: {"pass": True, "note": "verified independently"}
        for key in (
            "quote",
            "chains",
            "separability",
            "readability",
            "context_neutrality",
            "exclusivity_and_modification",
        )
    },
    "separability_matrix": SEPARABILITY_MATRIX,
    "hypothesis_verdicts": [
        {"seat": n, "verdict": "keep-live", "note": "sound"} for n in (1, 2, 3, 4)
    ],
    "card": {"verdict": "admit", "sick_stage": None, "summary": "All six objects verified."},
}


def payload(base: dict, **overrides) -> dict:
    out = copy.deepcopy(base)
    out.update(overrides)
    return out
