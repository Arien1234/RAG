"""Adaptive semantic chunking (BGE-M3 adjacent-sentence distances)."""

from app.chunking.semantic.recursive import recursive_character_split
from app.chunking.semantic.sentence_splitter import Sentence, SentenceSplitter
from app.chunking.semantic.splitter import SemanticSplitResult, SemanticSplitter, should_trigger_semantic

__all__ = [
    "Sentence",
    "SentenceSplitter",
    "SemanticSplitter",
    "SemanticSplitResult",
    "should_trigger_semantic",
    "recursive_character_split",
]
