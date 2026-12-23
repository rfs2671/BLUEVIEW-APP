// THE 3D LIBRARY AS ONE FILE, fetched only when the 3D building is opened.
//
// ModelViewer.web.jsx used to ask for the four parts one by one with import(). Each part needs `three` itself, and what
// several on-demand parts share is moved by the bundler into a "common" file that EVERY page loads before its first
// screen: 800 KB of 3D library on the project list. Asked for as one module there is nothing to share, so all of it
// stays in one on-demand file. Nothing may import this file except through import().
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

export { THREE, GLTFLoader, OrbitControls, mergeGeometries };
