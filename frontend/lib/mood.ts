'use client';
import { useEffect } from 'react';

export const MOOD_IDS = ['mind-bending', 'dark', 'atmospheric', 'feel-good', 'emotional', 'intense', 'adrenaline', 'high'];

/** Light the page in a mood's colour and lettering for as long as the calling page is open. */
export function useMood(mood: string) {
  useEffect(() => {
    document.body.dataset.mood = mood;
    return () => { document.body.dataset.mood = 'any'; };
  }, [mood]);
}

// Same values as the --wdth and --wght pairs in globals.css, so each mood's name is always set in its own voice.
const VOICES: Record<string, [width: number, weight: number]> = {
  any: [100, 700], 'mind-bending': [150, 400], dark: [66, 600], atmospheric: [145, 250],
  'feel-good': [120, 850], emotional: [85, 350], intense: [75, 900], adrenaline: [140, 900], high: [150, 650],
};
export const voice = (mood: string) => {
  const [width, weight] = VOICES[mood] ?? VOICES.any;
  return { '--wdth': width, '--wght': weight } as React.CSSProperties;
};
