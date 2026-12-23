// Text on the plan-tool screens: the same Text, with sheet numbers ("A-401.00") kept on one line.
import React from 'react';
import { Text } from 'react-native';
import { keepSheets } from '../utils/sheetText';

const keep = (c) => (Array.isArray(c) ? c.map(keep) : keepSheets(c));

export default function PlanText({ children, ...props }) {
  return <Text {...props}>{keep(children)}</Text>;
}
