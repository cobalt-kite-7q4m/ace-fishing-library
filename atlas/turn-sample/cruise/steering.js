// World space is Y-up. The quaternion rotates the caller's native forward/up axes.
// Cruise speeds are in body lengths/second, measured from the three gallery pilots.
// Angular limits use the peak yaw of each existing 60-degree quick-turn GLB.
// Radius (body lengths) and turnSpeed (body lengths/second) come from the
// curved portions of both quick-turn samples. Damping and bank are preview settings.
const profiles = {
  feb_fi_0309_01: { cruise: .371, radius: .637, turnSpeed: .904, maxTurn: 1.455, bankLimit: .13 },
  feb_fi_0651_01: { cruise: .297, radius: .635, turnSpeed: .905, maxTurn: 1.430, bankLimit: .10 },
  feb_fi_0298_01: { cruise: .374, radius: 1.557, turnSpeed: 1.101, maxTurn: .741, bankLimit: .20 }
};

const worldUp = [0, 1, 0];
const dot = (a, b) => a.reduce((sum, x, i) => sum + x * b[i], 0);
const cross = ([x,y,z], [u,v,w]) => [y*w-z*v, z*u-x*w, x*v-y*u];
const add = (a,b) => a.map((x,i) => x + b[i]);
const scale = (a,k) => a.map(x => x*k);
const subtract = (a,b) => a.map((x,i) => x-b[i]);
const norm = a => Math.hypot(...a);
const clamp = (x,low,high) => Math.max(low, Math.min(high,x));

function direction(vector) {
  if (vector?.length !== 3 || !Array.from(vector).every(Number.isFinite)) return null;
  const largest = Math.max(...Array.from(vector, Math.abs));
  if (!largest) return null;
  const bounded = Array.from(vector, x => x / largest);
  return scale(bounded, 1 / norm(bounded));
}

const perpendicular = (a, normal) => subtract(a, scale(normal, dot(a,normal)));

function axisAngle(axis, radians) {
  return [...scale(axis, Math.sin(radians / 2)), Math.cos(radians / 2)];
}

function compose(left, right) {
  const a = left.slice(0,3), b = right.slice(0,3);
  const xyz = add(add(scale(a,right[3]),scale(b,left[3])),cross(a,b));
  const q = [...xyz,left[3]*right[3]-dot(a,b)];
  return scale(q,1/norm(q));
}

function rotate(q, v) {
  const axis = q.slice(0,3);
  const twiceCross = scale(cross(axis,v),2);
  return add(v,add(scale(twiceCross,q[3]),cross(axis,twiceCross)));
}

export function createSwimmer({modelId, profile: row, bodyLength = 1, forward = [0,0,-1],
                              up = worldUp, position = [0,0,0]} = {}) {
  const profile = row?.motion ?? profiles[String(modelId).toLowerCase()];
  if (!profile || !['cruise','radius','turnSpeed','maxTurn','bankLimit'].every(
    key => Number.isFinite(profile[key]) && profile[key] > 0
  ) || (row?.id && row.id.toLowerCase() !== String(modelId).toLowerCase())) {
    throw new Error('该模型缺少有效的游速和转弯半径标定。');
  }
  const nativeForward = direction(forward);
  if (!nativeForward || !Number.isFinite(bodyLength) || bodyLength <= 0 ||
      position.length !== 3 || !Array.from(position).every(Number.isFinite)) {
    throw new TypeError('Invalid swimming axes, length or position');
  }
  const suppliedUp = direction(up) || worldUp;
  const referenceUp = Math.abs(dot(nativeForward,suppliedUp)) < .99999 ? suppliedUp :
    (Math.abs(nativeForward[2]) < .85 ? [0,0,1] : [1,0,0]);
  const nativeUp = direction(perpendicular(referenceUp,nativeForward));
  const origin = Array.from(position);
  const cruisingSpeed = bodyLength * profile.cruise;
  const state = {};
  let target, angularVelocity, rollRate, courseOrientation, courseUp;
  let rollTarget, bodyRollRate;

  function reset() {
    target = [...nativeForward];
    angularVelocity = [0,0,0];
    rollRate = 0;
    rollTarget = 0;
    bodyRollRate = 0;
    courseOrientation = [0,0,0,1];
    courseUp = [...nativeUp];
    Object.assign(state, {
      position: [...origin], forward: [...nativeForward], up: [...nativeUp],
      quaternion: [0,0,0,1], speed: cruisingSpeed, gaitRate: .90, turnRate: 0, bank: 0, turn: 0, pitchTurn: 0
    });
    return state;
  }

  function setDirection(vector) {
    const requested = direction(vector);
    if (requested) target = requested;
    return Boolean(requested);
  }

  // A target posture uses the nearest equivalent angle. An intentional roll
  // keeps its winding count, so 360 degrees does not collapse to zero.
  function setRoll(angle) {
    if (!Number.isFinite(angle)) return;
    const delta = angle - state.bank;
    rollTarget = state.bank + Math.atan2(Math.sin(delta), Math.cos(delta));
  }

  function rollOnce(sign) {
    if (sign === 1 || sign === -1) rollTarget += sign * 2 * Math.PI;
  }

  function integrate(dt, effort, upcomingBend, pace, cadence, bankStrength) {
    const forward = state.forward, up = courseUp;
    const bodyUp = state.up, bodyRight = cross(forward,bodyUp);
    const turnNormal = cross(forward,target);
    const sine = norm(turnNormal);
    const cosine = clamp(dot(forward,target),-1,1);
    const angle = Math.atan2(sine,cosine);
    let axis = sine > 1e-10 ? scale(turnNormal,1/sine) : [0,0,0];

    // Near the antipode the cross product has no reliable turn side. Continue
    // the active arc, or initiate a lateral turn about the current dorsal axis.
    if (cosine < 0 && sine < .012) {
      axis = norm(angularVelocity) > .01 ? direction(angularVelocity) : scale(up,-1);
    }

    // Increase propulsion on a deliberate turn. Speed limits curvature, so
    // a slow approach and an abrupt target change still trace a visible arc.
    const demand = Math.max(clamp(angle / (Math.PI / 3), 0, 1), upcomingBend);
    const drive = demand * demand * (3 - 2 * demand);
    const desiredSpeed = bodyLength * (profile.cruise + drive * (profile.turnSpeed - profile.cruise))
      * (.92 + .16 * effort) * pace;
    const previousSpeed = state.speed;
    const response = -Math.expm1(-dt / .38);
    state.speed += (desiredSpeed - state.speed) * response;
    state.gaitRate += ((.90 + .10 * drive) * cadence - state.gaitRate) * response;
    const curvatureLimit = (previousSpeed + state.speed) * .5 / (bodyLength * profile.radius);
    const requestedRate = Math.min(profile.maxTurn, curvatureLimit, angle * 2.6);
    const change = subtract(scale(axis,requestedRate),angularVelocity);
    const maxChange = profile.maxTurn * 3.5 * dt;
    angularVelocity = add(angularVelocity, scale(change,Math.min(1,maxChange / (norm(change) || 1))));
    angularVelocity = perpendicular(angularVelocity,forward);
    const turnRate = Math.min(norm(angularVelocity), curvatureLimit);
    if (turnRate > 0) angularVelocity = scale(angularVelocity, turnRate / norm(angularVelocity));
    const turnAxis = turnRate > 0 ? scale(angularVelocity,1/turnRate) : worldUp;
    const arc = axisAngle(turnAxis,turnRate*dt);
    let orientation = compose(arc,courseOrientation);
    const nextForward = rotate(orientation,nativeForward);
    const transportedUp = rotate(orientation,nativeUp);

    // Parallel transport gives a continuous dorsal direction even when the
    // path points vertically. Restore level gradually where gravity has a
    // meaningful projection onto the plane perpendicular to travel.
    const upright = perpendicular(worldUp,nextForward);
    const horizontal = norm(upright);
    let requestedRoll = 0;
    if (horizontal > 1e-8) {
      const desiredUp = scale(upright,1/horizontal);
      const sinRoll = dot(nextForward,cross(transportedUp,desiredUp));
      const cosRoll = clamp(dot(transportedUp,desiredUp),-1,1);
      let error = Math.atan2(sinRoll,cosRoll);
      if (cosRoll < -.995 && Math.abs(rollRate) > .01) error = Math.sign(rollRate)*Math.abs(error);
      const authority = horizontal*horizontal / (horizontal*horizontal + .10);
      requestedRoll = clamp(error*1.8,-.85,.85)*authority;
    }
    rollRate += clamp(requestedRoll-rollRate,-2.5*dt,2.5*dt);
    orientation = compose(axisAngle(nextForward,rollRate*dt),orientation);
    courseOrientation = orientation;
    courseUp = rotate(orientation,nativeUp);
    // Bank into lateral acceleration (v * yaw rate), scaled to this fish's
    // own reference turn. The gains describe the gallery animation.
    const acceleration = -dot(angularVelocity,up) * state.speed / bodyLength;
    const referenceAcceleration = profile.turnSpeed ** 2 / profile.radius;
    const load = acceleration / referenceAcceleration;
    const engage = clamp((Math.abs(load)-.16)/.72,0,1);
    const maxBank = Math.min(.80,6.3*profile.bankLimit);
    const turnBank = Math.sign(load)*maxBank*bankStrength*engage*engage*(3-2*engage);
    const error = rollTarget + turnBank - state.bank;
    const peak = clamp(profile.maxTurn * 1.7, 1.1, 2.8);
    const wanted = clamp(error * 3.2,-peak,peak);
    bodyRollRate += (wanted - bodyRollRate) * -Math.expm1(-dt/.12);
    state.bank += bodyRollRate * dt;
    state.quaternion = compose(axisAngle(nextForward,state.bank),courseOrientation);
    state.forward = nextForward;
    state.up = rotate(state.quaternion,nativeUp);
    state.turn = clamp(-dot(angularVelocity,bodyUp)/profile.maxTurn,-1,1);
    state.pitchTurn = clamp(dot(angularVelocity,bodyRight)/profile.maxTurn,-1,1);
    state.turnRate = turnRate;

    const middleHeading = direction(add(forward,nextForward));
    state.position = add(state.position,scale(middleHeading,(previousSpeed+state.speed)*.5*dt));
  }

  function step(dt, {tailEffort = .5, upcomingBend = 0, pace = 1, cadence = 1, bankStrength = 1} = {}) {
    if (!Number.isFinite(dt) || dt <= 0) return state;
    // A suspended tab resumes locally instead of jumping across the gallery.
    const duration = Math.min(.25,dt);
    const count = Math.max(1,Math.ceil(duration*120-1e-9));
    const effort = Number.isFinite(tailEffort) ? clamp(tailEffort,0,1) : .5;
    const anticipation = Number.isFinite(upcomingBend) ? clamp(upcomingBend,0,1) : 0;
    const speedScale = Number.isFinite(pace) ? clamp(pace,.15,1.25) : 1;
    const beatScale = Number.isFinite(cadence) ? clamp(cadence,.4,1.25) : 1;
    const bankScale = Number.isFinite(bankStrength) ? clamp(bankStrength,0,1) : 1;
    for (let i=0; i<count; i++) integrate(duration/count,effort,anticipation,speedScale,beatScale,bankScale);
    return state;
  }

  reset();
  return {state, setDirection, setRoll, rollOnce, step, reset};
}
