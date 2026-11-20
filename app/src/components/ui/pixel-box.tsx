// A box with stepped "pixel" corners, like an RPG text box. React Native can't clip a
// view to a polygon, so the corners are "cut" by painting small squares in `cut` - the
// color of whatever is behind the box. A box straddling two surfaces (a nameplate
// hanging over a card's edge) gives the bottom its own.
//
// For a bordered box, nest two: the outer one filled with the border color and
// `padding: step`, the inner one filled with the background and cut with the border
// color - the border then follows the steps.
import { StyleSheet, View, type ViewProps } from 'react-native';

type Props = ViewProps & {
  fill: string;
  // Must be opaque: it paints over the box's own fill
  cut: string;
  cutBottom?: string;
  step?: number;
};

export function PixelBox({ fill, cut, cutBottom = cut, step = 3, style, children, ...rest }: Props) {
  const long = step * 2;
  const corner = (key: string, color: string, v: 'top' | 'bottom', h: 'left' | 'right') => (
    <View key={key} pointerEvents="none" style={StyleSheet.absoluteFill}>
      <View style={{ position: 'absolute', [v]: 0, [h]: 0, width: long, height: step, backgroundColor: color }} />
      <View style={{ position: 'absolute', [v]: 0, [h]: 0, width: step, height: long, backgroundColor: color }} />
    </View>
  );

  return (
    <View style={[{ backgroundColor: fill }, style]} {...rest}>
      {children}
      {corner('tl', cut, 'top', 'left')}
      {corner('tr', cut, 'top', 'right')}
      {corner('bl', cutBottom, 'bottom', 'left')}
      {corner('br', cutBottom, 'bottom', 'right')}
    </View>
  );
}
