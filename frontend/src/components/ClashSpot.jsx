/**
 * A picture of one spot on a clash item, drawn from the item's own numbers (no drawing is kept or shown):
 * the concrete in grey, the pipes the plumbing drawing draws in blue, the holes the sleeve drawing draws
 * as green rings. A person who does not read drawings can see at a glance that the blue is in the grey and
 * that no green ring is around it.
 */
import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import Svg, { Polygon, Circle, Rect, Polyline, Text as SvgText } from 'react-native-svg';

const MIN_PIPE_R = 2.2;       // inches; a drawn pipe is a few tenths of an inch at the drawing's scale: drawn larger to be seen
const MIN_RING_R = 1.6;

export default function ClashSpot({ spot, colors, words }) {
  if (!spot || !spot.w_in || !spot.h_in || !Array.isArray(spot.wall) || !spot.wall.length) return null;
  const grey = colors && colors.text && colors.text.secondary ? colors.text.secondary : '#777';
  const pts = spot.wall.map((p) => `${p[0]},${p[1]}`).join(' ');
  const pipes = Array.isArray(spot.pipes) ? spot.pipes : [];
  const rings = Array.isArray(spot.sleeves) ? spot.sleeves : [];
  const runs = Array.isArray(spot.runs) ? spot.runs : [];
  const isSleeve = spot.source === 'sleeve';
  const noSheet = spot.sleeve_sheet === false;
  const what = spot.what === 'column' ? 'concrete column' : spot.what === 'beam' ? 'concrete beam' : 'concrete wall';
  return (
    <View style={styles.wrap} accessible accessibilityLabel={`Picture of the spot: ${pipes.length} pipe marks on a ${what}`}>
      <Svg width="100%" viewBox={`0 0 ${spot.w_in} ${spot.h_in}`} style={{ aspectRatio: spot.w_in / spot.h_in, maxHeight: 260 }}>
        <Rect x="0" y="0" width={spot.w_in} height={spot.h_in} fill="#FFFFFF" stroke="#CCCCCC" strokeWidth="0.6" />
        {(Array.isArray(spot.context) ? spot.context : []).map((c, i) => (
          <Polygon key={`c${i}`} points={(c.polygon || []).map((q) => `${q[0]},${q[1]}`).join(' ')} fill="#E4E4E4" stroke="#C4C4C4" strokeWidth="0.5" />
        ))}
        {(Array.isArray(spot.labels) ? spot.labels : []).map((l, i) => (
          <SvgText key={`l${i}`} x={l.x} y={l.y} fontSize="7" fill="#8A8A8A" textAnchor="middle">{l.text}</SvgText>
        ))}
        <Polygon points={pts} fill="#B9B9B9" stroke="#555555" strokeWidth="0.8" />
        {rings.map((r, i) => (
          <Circle key={`s${i}`} cx={r.x} cy={r.y} r={Math.max(r.r, MIN_RING_R)} fill="none" stroke="#1E8E3E" strokeWidth="1.2" />
        ))}
        {runs.map((r, i) => (
          <Polyline key={`r${i}`} points={r.map((q) => `${q[0]},${q[1]}`).join(' ')} fill="none" stroke="#1A5FD0" strokeWidth="2.4" />
        ))}
        {pipes.map((p, i) => (
          <Circle key={`p${i}`} cx={p.x} cy={p.y} r={Math.max(p.r, MIN_PIPE_R)} fill="#1A5FD0" stroke="#0B2E73" strokeWidth="0.6" />
        ))}
      </Svg>
      <View style={styles.legend}>
        {words ? <Text style={[styles.t, { color: grey }]}>{words}</Text> : null}
        <View style={styles.row}><View style={[styles.sw, { backgroundColor: '#B9B9B9', borderColor: '#555' }]} />
          <Text style={[styles.t, { color: grey }]}>{`The ${what}`}</Text></View>
        {pipes.length || runs.length ? (
          <View style={styles.row}><View style={[styles.sw, { backgroundColor: '#1A5FD0', borderColor: '#0B2E73' }]} />
            <Text style={[styles.t, { color: grey }]}>{runs.length ? 'The pipe on the plumbing drawing' : 'Pipes on the plumbing drawing'}</Text></View>
        ) : null}
        {noSheet && !isSleeve ? null : (
          <View style={styles.row}><View style={[styles.sw, { backgroundColor: '#FFFFFF', borderColor: '#1E8E3E', borderRadius: 8 }]} />
            <Text style={[styles.t, { color: grey }]}>{isSleeve ? 'Holes on the sleeve drawing (the one in question touches or is in the concrete)' : rings.length ? 'Holes on the sleeve drawing' : 'No hole drawn here on the sleeve drawing'}</Text></View>
        )}
        {Array.isArray(spot.labels) && spot.labels.length ? (
          <View style={styles.row}><View style={[styles.sw, { backgroundColor: '#FFFFFF', borderColor: '#C4C4C4' }]} />
            <Text style={[styles.t, { color: grey }]}>Room names and other concrete, in light grey, to find the spot</Text></View>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: 6, marginTop: 4 },
  legend: { gap: 2 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  sw: { width: 16, height: 16, borderWidth: 1.5 },
  t: { fontSize: 16, lineHeight: 24, flexShrink: 1 },
});
