"""Render the cast-bronze toll for the village council at the game's native volume."""
from pathlib import Path
import wave

import numpy as np


def render():
    rate = 32000
    time = np.arange(round(2.9 * rate)) / rate
    strike = np.zeros_like(time)
    # The hum outlasts the prime. A slightly split tierce gives the bronze its beating tail.
    for frequency, amplitude, decay in [
        (131.5, .22, 1.12), (261.7, .36, .94), (313.4, .14, .76),
        (315.3, .06, .71), (392.1, .10, .62), (534.9, .15, .46),
        (749.3, .08, .29), (1113.4, .055, .13), (1702, .035, .045)
    ]:
        strike += amplitude * np.sin(2*np.pi*frequency*time) * np.exp(-time/decay)
    strike *= np.minimum(1, time/.0035)
    signal = strike.copy()
    for delay, amount in [(.089, .085), (.161, .049), (.237, .031)]:
        offset = round(delay * rate)
        signal[offset:] += amount * strike[:-offset]
    signal *= np.minimum(1, (time[-1]-time)/.2)
    pcm = np.rint(signal * (27000 / np.abs(signal).max())).astype('<i2')
    path = Path(__file__).resolve().parents[3] / 'Agents Arena/Assets/FordFlat/Resources/FordFlat/Hearth/CouncilToll.wav'
    with wave.open(str(path), 'wb') as output:
        output.setparams((1, 2, rate, len(pcm), 'NONE', 'not compressed'))
        output.writeframes(pcm.tobytes())


if __name__ == '__main__':
    render()
