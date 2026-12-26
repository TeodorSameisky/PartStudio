/* The 3D view of a footprint. Three.js is large, so this file is loaded only when it is needed. */
import {
  Box3,
  DirectionalLight,
  HemisphereLight,
  Mesh,
  MeshStandardMaterial,
  PerspectiveCamera,
  Scene,
  Sphere,
  WebGLRenderer,
} from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

const STEP = Math.PI / 12; // one press of an arrow key

/**
 * Show a GLB file inside an element. Returns what ends the view and frees its memory.
 *
 * It can always be turned. Zooming takes the mouse wheel and the arrow keys away from the page,
 * so that is only for a view that somebody opened.
 */
export async function showModel(frame: HTMLElement, file: ArrayBuffer, zoom: boolean) {
  const { scene: model } = await new GLTFLoader().parseAsync(file, "");
  model.traverse((item) => {
    if (item instanceof Mesh && item.material instanceof MeshStandardMaterial) {
      // The files only name colours. By default everything would be dark metal.
      item.material.metalness = 0;
      item.material.roughness = 0.55;
    }
  });

  const scene = new Scene();
  const light = new DirectionalLight(0xffffff, 2.2);
  light.position.set(-2, 5, 3);
  scene.add(model, light, new HemisphereLight(0xffffff, 0x8a8a8a, 1.9));

  const { center, radius } = new Box3().setFromObject(model).getBoundingSphere(new Sphere());
  const camera = new PerspectiveCamera(30, 1, radius / 50, radius * 50);
  camera.position.copy(center).add({ x: radius * 1.4, y: radius * 2.6, z: radius * 2.9 });

  // A canvas of its own for each view, because one that was given back cannot be used again.
  const canvas = document.createElement("canvas");
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  frame.append(canvas);
  // Nothing moves by itself, so there is only something to draw after a change.
  const draw = () => renderer.render(scene, camera);

  const controls = new OrbitControls(camera, canvas);
  controls.target.copy(center);
  controls.minDistance = radius * 0.3;
  controls.maxDistance = radius * 12;
  controls.enableZoom = zoom;
  controls.enablePan = zoom;
  // A finger that moves up or down on a small view scrolls the page.
  if (!zoom) canvas.style.touchAction = "pan-y";
  controls.addEventListener("change", draw);

  const moves: Record<string, () => void> = {
    ArrowLeft: () => controls.rotateLeft(-STEP),
    ArrowRight: () => controls.rotateLeft(STEP),
    ArrowUp: () => controls.rotateUp(-STEP),
    ArrowDown: () => controls.rotateUp(STEP),
    "+": () => controls.dollyIn(0.8), // to 80 % of the distance
    "-": () => controls.dollyOut(0.8),
  };
  const press = (event: KeyboardEvent) => {
    const move = moves[event.key];
    if (!move || event.ctrlKey || event.metaKey || event.altKey) return;
    event.preventDefault();
    move();
  };
  if (zoom) frame.addEventListener("keydown", press);

  const resized = new ResizeObserver(() => {
    const { clientWidth: width, clientHeight: height } = frame;
    renderer.setSize(width, height, false);
    camera.aspect = width / Math.max(height, 1);
    camera.updateProjectionMatrix();
    controls.update();
    draw();
  });
  resized.observe(frame);

  return () => {
    resized.disconnect();
    frame.removeEventListener("keydown", press);
    controls.dispose();
    model.traverse((item) => {
      if (item instanceof Mesh) item.geometry.dispose();
    });
    renderer.dispose();
    // Browsers allow only a few views at a time, and otherwise free them late.
    renderer.forceContextLoss();
    canvas.remove();
  };
}
