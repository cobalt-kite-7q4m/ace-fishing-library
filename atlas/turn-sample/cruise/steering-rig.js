// Source basis from 241 samples of each original ani_swim. Length is the
// original skinned mesh extent along its horizontal head-to-tail axis.
// The two ranges measure tail-axis yaw/pitch relative to the front segment.
// Gains and response times are tuning for these three gallery previews.
const profiles = {
  feb_fi_0309_01: {
    length: 0.82425497, forwardX: 0.006215, segments: 4,
    tailRange: [36.96, 17.94], gain: [0.60, 0.42],
  },
  feb_Fi_0651_01: {
    length: 0.91064818, forwardX: -0.003596, segments: 5,
    tailRange: [31.30, 3.34], gain: [0.55, 0.45],
  },
  feb_fi_0298_01: {
    length: 1.45831558, forwardX: -0.000635, segments: 5,
    tailRange: [20.80, 38.93], gain: [0.40, 0.45],
  },
};

export function createSteeringRig(THREE, asset, modelId, row) {
  const pilot = profiles[modelId];
  const profile = pilot || row;
  if (!profile) throw new Error('缺少该模型的转向标定。');
  if (row?.id && row.id.toLowerCase() !== modelId.toLowerCase()) throw new Error('骨架标定与模型编号不符。');
  const names = pilot ? Array.from({length: pilot.segments}, (_, i) =>
    'Bone_spine_' + String(i + 1).padStart(2, '0')) : row.spine;
  if (!Array.isArray(names) || names.length < 2 || new Set(names).size !== names.length) {
    throw new Error('原骨架缺少连续转向所需的脊柱标记。');
  }
  const spine = names.map(name => asset.getObjectByName(name) ||
    asset.getObjectByName(THREE.PropertyBinding.sanitizeNodeName(name)));
  // For 0514 the first landmark in the source chain is the unweighted parent
  // of three skin joints. It only contributes to heading and the torso anchor.
  let unweightedFirst = false;
  if (modelId.toLowerCase() === 'feb_fi_0514_01' && spine[0]?.isObject3D && !spine[0].isBone) {
    const skinJoints = new Set();
    asset.traverse(node => {
      if (node.isSkinnedMesh) node.skeleton.bones.forEach(bone => skinJoints.add(bone));
    });
    unweightedFirst = !skinJoints.has(spine[0]) && spine.slice(1).every(bone => skinJoints.has(bone));
  }
  if (spine.some((bone, i) => !(bone?.isBone || (i === 0 && unweightedFirst)) ||
      (i > 0 && bone.parent !== spine[i - 1]))) {
    throw new Error('模型脊柱与原骨架标定不一致。');
  }
  const length = pilot ? pilot.length : row.bodyLength;
  const axes = pilot ? [[pilot.forwardX, 0, -1], [0,1,0]] : [row.forward, row.up];
  if (!(Number.isFinite(length) && length > 0) ||
      !axes.every(a => Array.isArray(a) && a.length === 3 && a.every(Number.isFinite) && Math.hypot(...a) > 1e-6) ||
      !Array.isArray(profile.tailRange) || profile.tailRange.length !== 2 ||
      !profile.tailRange.every(n => Number.isFinite(n) && n >= 0)) {
    throw new Error('原骨架方向、体长或尾摆范围无效。');
  }
  const forward = new THREE.Vector3(...axes[0]).normalize();
  const up = new THREE.Vector3(...axes[1]).normalize();
  const right = new THREE.Vector3().crossVectors(forward, up);
  if (right.lengthSq() < 1e-8) throw new Error('原骨架前向与背向平行。');
  right.normalize();
  up.crossVectors(right, forward).normalize();
  const radians = Math.PI / 180;
  const gain = pilot ? pilot.gain : [.60, .42];
  const [yawLimit, pitchLimit] = profile.tailRange.map((range, i) => {
    const bend = range * .5 * gain[i];
    return radians * (pilot ? bend : Math.min(bend, [11.1, 3.8][i]));
  });

  // Bend only between shoulder and last tail control. Distributing curvature
  // in proportion to native link length avoids a hinge at a single joint.
  const joints = spine.slice(1, -1).map((bone, i) => ({
    bone, weight: spine[i + 2].position.length(), source: new THREE.Quaternion(),
    yaw: 0, pitch: 0, response: 0.060 + 0.013 * i,
  }));
  const lengthSum = joints.reduce((sum, joint) => sum + joint.weight, 0);
  // Two-joint rigs have no middle vertebra. They retain their unmodified
  // native gait and use the same two-point shoulder anchoring below.
  if (joints.length && !(lengthSum > 0)) throw new Error('原骨架缺少有效脊柱长度。');
  for (const joint of joints) joint.weight /= lengthSum;

  const parentRotation = new THREE.Quaternion();
  const assetRotation = new THREE.Quaternion();
  const localBend = new THREE.Quaternion();
  const axis = new THREE.Vector3();
  let applied = false;

  function restore() {
    if (!applied) return;
    for (const joint of joints) joint.bone.quaternion.copy(joint.source);
    applied = false;
  }

  function reset() {
    restore();
    for (const joint of joints) {
      joint.yaw = 0;
      joint.pitch = 0;
    }
  }

  // Call restore() before mixer.update(). Each correction is relative to the
  // fresh source pose, including when the mixer reuses an unchanged property.
  function apply(state, dt) {
    restore();
    asset.getWorldQuaternion(assetRotation);
    const magnitude = Math.max(1, Math.hypot(state.turn, state.pitchTurn));
    let yaw = state.turn / magnitude;
    let pitch = state.pitchTurn / magnitude;
    for (const joint of joints) {
      joint.source.copy(joint.bone.quaternion);
      const blend = -Math.expm1(-Math.max(0, dt) / joint.response);
      joint.yaw += (yaw - joint.yaw) * blend;
      joint.pitch += (pitch - joint.pitch) * blend;
      yaw = joint.yaw;
      pitch = joint.pitch;
      // The head takes the new course while posterior segments trail it.
      // With forward near -Z, +Y bends the posterior forward axis left,
      // and -right bends it down when the fish pitches up.
      axis.copy(up).multiplyScalar(yaw * yawLimit)
        .addScaledVector(right, -pitch * pitchLimit);
      const angle = axis.length();
      if (angle < 1e-8) continue;
      joint.bone.parent.getWorldQuaternion(parentRotation);
      axis.multiplyScalar(1 / angle).applyQuaternion(assetRotation)
        .applyQuaternion(parentRotation.invert());
      localBend.setFromAxisAngle(axis, angle * joint.weight);
      joint.bone.quaternion.premultiply(localBend);
    }
    applied = true;
  }

  // The native meshes are offset from their GLB origins. Align the same
  // shoulder-weighted backbone point used in the baked cruise pilot to the
  // path after the mixer and bending pass, including at the initial pose.
  const weights = spine.map((_, i) =>
    Math.exp(-0.5 * ((i / (spine.length - 1) - 0.28) / 0.28) ** 2));
  const total = weights.reduce((sum, value) => sum + value, 0);
  const center = new THREE.Vector3();
  const point = new THREE.Vector3();
  const destination = new THREE.Vector3();
  const parentInverse = new THREE.Matrix4();

  function anchor(pivot, worldPosition) {
    asset.updateWorldMatrix(true, true);
    center.set(0, 0, 0);
    for (let i = 0; i < spine.length; i++) {
      center.addScaledVector(point.setFromMatrixPosition(spine[i].matrixWorld), weights[i] / total);
    }
    destination.fromArray(worldPosition);
    // pivot.position is in its parent's frame. This also works if the
    // display scene has a rotated or uniformly scaled parent container.
    if (pivot.parent) {
      parentInverse.copy(pivot.parent.matrixWorld).invert();
      center.applyMatrix4(parentInverse);
      destination.applyMatrix4(parentInverse);
    }
    pivot.position.add(destination.sub(center));
  }

  return {forward: forward.toArray(), up: up.toArray(), bodyLength: length, restore, apply, reset, anchor};
}
