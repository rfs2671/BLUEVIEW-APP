/** THE WORDS OF THE WALK. Pure. Nothing here says that a door, a stair or a way up was read when it was not. */
import { floorName } from './modelViewerWords';

export const WALK_WORDS = {
  start: 'Walk through',
  startLong: 'Walk through the building. You stand inside it and look round.',
  label: 'A walk inside the building',
  going: 'Going inside',
  leave: 'Leave', leaveLong: 'Leave the walk and go back to the building',
  pickLong: 'Choose a floor',
  toStairs: 'Walk to the stairs',
  noStair: 'No stair was read here. Choose a floor above.',
  planLong: 'Make the floor plan bigger',
  pickPlace: 'Tap a place to go there',
  closePlan: 'Close the floor plan',
  aboutLong: 'What this walk is drawn from',
  truth: 'Drawn from the plans. Some doors may be missing, and the steps are drawn to fit between the floors.',
  wayUnread: 'The plans do not print which way some of the stairs go up.',
  stick: 'Thumb stick: push it the way you want to walk',
  hintTouch: 'Tap the floor to walk there. Drag to look round.',
  hintKeys: 'Click the floor to walk there. Drag to look round. The arrow keys walk and turn.',
  edge: 'The floor ends here.',
  noDoor: 'No door was read here',
  through: 'Go through',
};

export const floorTitle = (level) => floorName(level);
/** "Up to 3rd floor", "Down to 1st floor", "Up to the roof". */
export function stairButton(up, level) {
  const n = floorName(level);
  return `${up ? 'Up' : 'Down'} to ${/^\d/.test(n) ? n : `the ${n.charAt(0).toLowerCase()}${n.slice(1)}`}`;
}
