"""
Logging configuration for DDR Generator.

Uses loguru for structured, readable logging with automatic rotation.
Configured once at application startup — all modules import the shared logger.
"""

import sys

from loguru import logger

from config import settings


def setup_logging() -> None:
    """
    Configure application-wide logging.

    Removes default stderr handler and replaces it with a formatted one.
    Adds file logging with rotation for production traceability.
    """
    # Remove default handler
    logger.remove()

    # Console handler — human-readable format
    logger.add(
        sys.stderr,
        level=settings.log_level,
        format=(
            "<green>{time:HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> — "
            "<level>{message}</level>"
        ),
        colorize=True,
    )

    # File handler — full detail with rotation
    settings.ensure_dirs()
    logger.add(
        settings.output_dir / "ddr_generator.log",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} — {message}",
        rotation="10 MB",
        retention="7 days",
        compression="zip",
    )

    logger.info("Logging initialized at level={}", settings.log_level)
