/**
 * THE 3D LIBRARY, IN ONE PIECE THAT IS FETCHED ONLY FOR THE 3D BUILDING.
 *
 * This is the ONLY file that names the 3D library, and it is reached ONLY through a dynamic import (loadThree in
 * modelViewerWarm.web.js). That matters more than it looks: the bundler puts any module that two on-demand pieces share into a
 * "common" piece, and the common piece is loaded by EVERY page of the app. When the viewer asked for the library, its controls
 * and its geometry tools as separate on-demand pieces, the library was common to all of them, so every person on every screen
 * downloaded it before they could log in. One door, one piece.
 *
 * Nothing else may import this file with a plain import, and no other file may import the library at all:
 * src/utils/planTools.test.cjs holds both rules.
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

export { THREE, GLTFLoader, OrbitControls };
