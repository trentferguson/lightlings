// The expedition scene's pieces: a strip of night sky tinted by the destination's
// color, and a dotted trail across it. Board offers, the send screen and fireteams that
// are out all draw the same scene (seats or companions at the start of the trail, the
// destination's icon at the far end), so an offer, the fireteam you're picking for it
// and that fireteam walking it look like one thing.
import { useState } from 'react';
import { StyleSheet, View, type ViewProps } from 'react-native';

const STARS = [
  { left: '8%', top: 14, size: 2, opacity: 0.5 },
  { left: '22%', top: 34, size: 2, opacity: 0.3 },
  { left: '37%', top: 10, size: 3, opacity: 0.45 },
  { left: '55%', top: 28, size: 2, opacity: 0.35 },
  { left: '68%', top: 12, size: 2, opacity: 0.5 },
  { left: '83%', top: 30, size: 3, opacity: 0.3 },
  { left: '94%', top: 16, size: 2, opacity: 0.4 },
] as const;

const SKY = '#1A1D33';

export function SceneSky({
  color,
  height,
  style,
  children,
  ...rest
}: ViewProps & { color: string; height: number }) {
  return (
    <View
      style={[
        styles.sky,
        { height, experimental_backgroundImage: `linear-gradient(180deg, ${color}30 0%, ${color}00 85%)` },
        style,
      ]}
      {...rest}>
      {STARS.map((star, i) => (
        <View
          key={i}
          pointerEvents="none"
          style={[
            styles.star,
            { left: star.left, top: star.top, width: star.size, height: star.size, opacity: star.opacity },
          ]}
        />
      ))}
      {children}
    </View>
  );
}

const DOT = 3;
const DOT_GAP = 10;

export function TrailDots({ color }: { color: string }) {
  const [width, setWidth] = useState(0);
  const count = Math.max(0, Math.floor((width + DOT_GAP - DOT) / DOT_GAP));
  return (
    <View style={styles.trail} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
      {Array.from({ length: count }, (_, i) => (
        <View key={i} style={[styles.dot, { backgroundColor: `${color}8C` }]} />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  sky: { backgroundColor: SKY, overflow: 'hidden' },
  star: { position: 'absolute', backgroundColor: '#FFFFFF' },
  trail: {
    flex: 1,
    flexDirection: 'row',
    gap: DOT_GAP - DOT,
    height: DOT,
    overflow: 'hidden',
    alignSelf: 'flex-end',
    marginBottom: 4,
  },
  dot: { width: DOT, height: DOT },
});
