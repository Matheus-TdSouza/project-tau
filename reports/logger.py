# reports/logger.py
"""
Daily rotating log system.
Uses only stdlib logging (no extra dependency).
"""

import logging
import os
from logging.handlers import TimedRotatingFileHandler

os.makedirs('logs', exist_ok=True)

_handler = TimedRotatingFileHandler(
    filename='logs/bot.log',
    when='midnight',
    interval=1,
    backupCount=30,
    encoding='utf-8',
)
_handler.setFormatter(logging.Formatter(
    '%(asctime)s | %(levelname)-8s | %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
))

logger = logging.getLogger('project_tau')
logger.setLevel(logging.DEBUG)
logger.addHandler(_handler)

# Also prints to console
_console = logging.StreamHandler()
_console.setFormatter(logging.Formatter('%(asctime)s | %(levelname)-8s | %(message)s',
                                         datefmt='%H:%M:%S'))
logger.addHandler(_console)
