/**
 * Visual sensor editor, shown in the "Sensors" step of the integration's options.
 *
 * Home Assistant renders a form field of selector type X with the element <ha-selector-X>,
 * so defining that element is enough to plug the editor into the options dialog. The backend
 * counterpart is SensorMapSelector in config_flow.py.
 *
 * The value is a list of {entity, x, y, label?}, in the same coordinates as the walls.
 */

const ELEMENT_NAME = 'ha-selector-temperature_map_sensors';

// Properties set by Home Assistant
const PROPERTIES = ['hass', 'selector', 'value', 'label', 'disabled'];

// Space around the content, same as in the rendered image
const PADDING = 40;
// How close to the edge of the map a sensor can be moved
const EDGE = 10;
// Size of the map when there are no walls to define it
const DEFAULT_WIDTH = 400;
const DEFAULT_HEIGHT = 300;
// Pointer movement, in pixels, that turns a click into a drag
const DRAG_THRESHOLD = 4;

const SVG_NS = 'http://www.w3.org/2000/svg';

const TEMPLATE = `
  <style>
    :host { display: block; }
    [hidden] { display: none !important; }
    .toolbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 8px;
    }
    .title { font-weight: 500; }
    ha-alert { display: block; margin-bottom: 8px; }
    .map {
      position: relative;
      margin: 0 auto;
      border-radius: 8px;
      background: var(--secondary-background-color, #f5f5f5);
      user-select: none;
      -webkit-user-select: none;
    }
    svg { display: block; width: 100%; height: 100%; }
    line {
      stroke: var(--primary-text-color, #333);
      stroke-width: 2;
      stroke-linecap: round;
      vector-effect: non-scaling-stroke;
    }
    .marker {
      position: absolute;
      width: 32px;
      height: 32px;
      padding: 0;
      border: none;
      background: none;
      color: var(--primary-text-color, #333);
      font: inherit;
      transform: translate(-50%, -50%);
      cursor: grab;
      touch-action: none;
      outline: none;
    }
    .marker:disabled { cursor: default; }
    .marker.dragging { cursor: grabbing; }
    .marker.selected, .marker:focus-visible { z-index: 1; }
    .dot {
      position: absolute;
      inset: 8px;
      box-sizing: border-box;
      border: 2px solid #333;
      border-radius: 50%;
      background: #fff;
      color: #fff;
      font-size: 12px;
      font-weight: 700;
      line-height: 12px;
      text-align: center;
    }
    .marker:hover .dot { transform: scale(1.15); }
    .marker.unavailable .dot { border-style: dashed; background: #bdbdbd; }
    .marker.missing .dot {
      inset: 6px;
      border-color: #fff;
      background: var(--error-color, #db4437);
      line-height: 16px;
    }
    .marker.missing .dot::before { content: "!"; }
    .marker.selected .dot { box-shadow: 0 0 0 4px var(--primary-color, #03a9f4); }
    .marker:focus-visible .dot { outline: 2px solid var(--primary-text-color, #333); outline-offset: 5px; }
    .name {
      position: absolute;
      top: 28px;
      left: 50%;
      max-width: 110px;
      overflow: hidden;
      transform: translateX(-50%);
      font-size: 12px;
      line-height: 16px;
      text-overflow: ellipsis;
      white-space: nowrap;
      pointer-events: none;
    }
    .marker.missing .name { color: var(--error-color, #db4437); }
    .panel {
      display: flex;
      flex-direction: column;
      gap: 12px;
      margin-top: 16px;
    }
    .status { color: var(--secondary-text-color, #727272); }
    .status.missing { color: var(--error-color, #db4437); }
    .actions { display: flex; justify-content: flex-end; }
  </style>
  <div class="toolbar">
    <span class="title"></span>
    <ha-button class="add" size="small" appearance="filled">Add sensor</ha-button>
  </div>
  <ha-alert class="missing-alert" alert-type="error" hidden></ha-alert>
  <div class="map"><svg preserveAspectRatio="none"></svg></div>
  <div class="panel add-panel" hidden>
    <ha-selector class="add-entity"></ha-selector>
    <div class="actions"><ha-button class="cancel" size="small" appearance="plain">Cancel</ha-button></div>
  </div>
  <div class="panel edit-panel" hidden>
    <div class="status"></div>
    <ha-selector class="edit-entity"></ha-selector>
    <ha-selector class="edit-label"></ha-selector>
    <div class="actions">
      <ha-button class="remove" size="small" appearance="plain" variant="danger">Remove sensor</ha-button>
    </div>
  </div>
`;

const clamp = (value, min, max) => Math.min(Math.max(value, min), max);

class SensorMapSelector extends HTMLElement {
  constructor() {
    super();
    this._sensors = [];
    this._selected = null; // Index of the selected sensor
    this._adding = false;
    this._drag = null;
    this._ignoreClick = false;
    this._bounds = null;
    this._markers = [];

    const root = this.attachShadow({ mode: 'open' });
    root.innerHTML = TEMPLATE;
    const find = (selector) => root.querySelector(selector);
    this._elements = {
      title: find('.title'),
      add: find('.add'),
      alert: find('.missing-alert'),
      map: find('.map'),
      svg: find('svg'),
      addPanel: find('.add-panel'),
      addEntity: find('.add-entity'),
      cancel: find('.cancel'),
      editPanel: find('.edit-panel'),
      status: find('.status'),
      editEntity: find('.edit-entity'),
      editLabel: find('.edit-label'),
      remove: find('.remove'),
    };

    const { add, cancel, remove, map, addEntity, editEntity, editLabel } = this._elements;
    add.addEventListener('click', () => this._startAdding());
    cancel.addEventListener('click', () => this._select(null));
    remove.addEventListener('click', () => this._removeSelected());
    map.addEventListener('click', (ev) => this._onMapClick(ev));

    addEntity.label = 'Sensor to add';
    addEntity.selector = this._entitySelector([]);
    editEntity.label = 'Sensor';
    editEntity.selector = this._entitySelector([]);
    editLabel.label = 'Label (optional)';
    editLabel.required = false;
    editLabel.selector = { text: {} };
    this._onFieldChange(addEntity, (entity) => entity && this._addSensor(entity));
    this._onFieldChange(editEntity, (entity) => entity && this._editSelected({ entity }));
    this._onFieldChange(editLabel, (label) => this._editSelected({ label: label || undefined }));
  }

  connectedCallback() {
    // Properties set before this file was loaded hide the accessors below, so set them again
    for (const name of PROPERTIES) {
      if (Object.hasOwn(this, name)) {
        const value = this[name];
        delete this[name];
        this[name] = value;
      }
    }
    this._requestRender();
  }

  set hass(hass) {
    const old = this._hass;
    this._hass = hass;
    this._elements.addEntity.hass = hass;
    this._elements.editEntity.hass = hass;
    this._elements.editLabel.hass = hass;
    // This is set on every state change in Home Assistant, most of which don't matter here
    if (!old || this._sensors.some(({ entity }) => old.states[entity] !== hass.states[entity])) {
      this._requestRender();
    }
  }

  get hass() {
    return this._hass;
  }

  set selector(selector) {
    const config = Object.values(selector)[0];
    if (JSON.stringify(config) === JSON.stringify(this._config)) return;
    this._config = config;
    this._bounds = null;
    this._requestRender();
  }

  set value(value) {
    // This is set again on every state change in Home Assistant, even in the middle of a drag,
    // and changes made here come back as a new value. Neither should reset the editor.
    const serialized = JSON.stringify(value ?? []);
    if (serialized === this._lastValue) return;
    this._lastValue = serialized;
    this._sensors = JSON.parse(serialized);
    this._selected = null;
    this._bounds = null;
    this._requestRender();
  }

  get value() {
    return this._sensors;
  }

  set label(label) {
    this._elements.title.textContent = label ?? '';
  }

  set disabled(disabled) {
    this._disabled = Boolean(disabled);
    this._requestRender();
  }

  // --- Changing sensors

  _startAdding() {
    this._selected = null;
    this._adding = true;
    this._requestRender();
    this._reveal(this._elements.addPanel);
  }

  _addSensor(entity) {
    this._sensors.push({ entity, ...this._findFreeSpot() });
    this._select(this._sensors.length - 1);
    this._emit();
  }

  _editSelected(changes) {
    const sensor = this._sensors[this._selected];
    if (!sensor) return;
    Object.assign(sensor, changes);
    if (sensor.label === undefined) delete sensor.label;
    this._requestRender();
    this._emit();
  }

  _removeSelected() {
    if (this._selected === null || this._disabled) return;
    this._sensors.splice(this._selected, 1);
    this._select(null);
    this._emit();
    // The focused element is gone, or now belongs to another sensor
    this._elements.add.focus();
  }

  _moveSensor(index, viewX, viewY) {
    const { width, height } = this._viewSize();
    const point = this._toModel(
      clamp(viewX, EDGE, width - EDGE),
      clamp(viewY, EDGE, height - EDGE),
    );
    // Only whole, non-negative coordinates are valid
    this._sensors[index].x = Math.max(0, Math.round(point.x));
    this._sensors[index].y = Math.max(0, Math.round(point.y));
    this._requestRender();
  }

  _select(index) {
    this._selected = index;
    this._adding = false;
    this._requestRender();
  }

  _emit() {
    this._lastValue = JSON.stringify(this._sensors);
    this.dispatchEvent(
      new CustomEvent('value-changed', {
        detail: { value: JSON.parse(this._lastValue) },
        bubbles: true,
        composed: true,
      }),
    );
  }

  /** Handle changes of a nested field, without the form taking them for changes of this one. */
  _onFieldChange(field, handler) {
    field.addEventListener('value-changed', (ev) => {
      ev.stopPropagation();
      handler(ev.detail.value);
    });
  }

  /** Find a place near the center of the map that isn't taken by another sensor. */
  _findFreeSpot() {
    const { width, height } = this._viewSize();
    const step = 30;
    for (let offset = 0; offset < Math.max(width, height) / 2; offset += step) {
      for (const [dx, dy] of [[0, 0], [1, 0], [0, 1], [-1, 0], [0, -1]]) {
        const x = width / 2 + dx * offset;
        const y = height / 2 + dy * offset;
        if (x < EDGE || y < EDGE || x > width - EDGE || y > height - EDGE) continue;
        const taken = this._sensors.some((sensor) => {
          const other = this._toView(sensor.x, sensor.y);
          return Math.hypot(other.x - x, other.y - y) < step;
        });
        if (!taken) return this._toStoredPoint(x, y);
      }
    }
    return this._toStoredPoint(width / 2, height / 2);
  }

  _toStoredPoint(viewX, viewY) {
    const point = this._toModel(viewX, viewY);
    return { x: Math.max(0, Math.round(point.x)), y: Math.max(0, Math.round(point.y)) };
  }

  // --- Coordinates. "Model" is what gets stored, "view" is what's shown, after rotation.

  _computeBounds() {
    const walls = this._config?.walls ?? [];
    const xs = [...walls.flatMap((w) => [w.x1, w.x2]), ...this._sensors.map((s) => s.x)];
    const ys = [...walls.flatMap((w) => [w.y1, w.y2]), ...this._sensors.map((s) => s.y)];
    if (!walls.length) {
      xs.push(0, DEFAULT_WIDTH);
      ys.push(0, DEFAULT_HEIGHT);
    }
    const x = Math.min(...xs) - PADDING;
    const y = Math.min(...ys) - PADDING;
    return {
      x,
      y,
      width: Math.max(...xs) + PADDING - x,
      height: Math.max(...ys) + PADDING - y,
    };
  }

  get _rotation() {
    return this._config?.rotation ?? 0;
  }

  _viewSize() {
    const { width, height } = this._bounds;
    return this._rotation % 180 ? { width: height, height: width } : { width, height };
  }

  /** Same transformation as _transform_point in heatmap/renderer.py. */
  _toView(modelX, modelY) {
    const { width, height } = this._bounds;
    const x = modelX - this._bounds.x;
    const y = modelY - this._bounds.y;
    switch (this._rotation) {
      case 90: return { x: height - y, y: x };
      case 180: return { x: width - x, y: height - y };
      case 270: return { x: y, y: width - x };
      default: return { x, y };
    }
  }

  _toModel(viewX, viewY) {
    const { x, y, width, height } = this._bounds;
    switch (this._rotation) {
      case 90: return { x: x + viewY, y: y + height - viewX };
      case 180: return { x: x + width - viewX, y: y + height - viewY };
      case 270: return { x: x + width - viewY, y: y + viewX };
      default: return { x: x + viewX, y: y + viewY };
    }
  }

  // --- Pointer and keyboard

  _onMapClick(ev) {
    if (this._ignoreClick) {
      this._ignoreClick = false;
      return;
    }
    const index = this._markers.indexOf(ev.target.closest('.marker'));
    this._select(index === -1 ? null : index);
    if (index !== -1) this._reveal(this._elements.editPanel);
  }

  _onPointerDown(index, ev) {
    this._ignoreClick = false;
    if (this._disabled || ev.button !== 0 || this._drag) return;
    const position = this._toView(this._sensors[index].x, this._sensors[index].y);
    const { width } = this._viewSize();
    this._drag = {
      index,
      pointerId: ev.pointerId,
      startX: ev.clientX,
      startY: ev.clientY,
      position,
      original: { ...this._sensors[index] },
      scale: width / this._elements.map.clientWidth,
      moved: false,
    };
    ev.currentTarget.setPointerCapture(ev.pointerId);
  }

  _onPointerMove(ev) {
    const drag = this._drag;
    if (drag?.pointerId !== ev.pointerId) return;
    const dx = ev.clientX - drag.startX;
    const dy = ev.clientY - drag.startY;
    if (!drag.moved && Math.hypot(dx, dy) < DRAG_THRESHOLD) return;
    drag.moved = true;
    this._moveSensor(
      drag.index,
      drag.position.x + dx * drag.scale,
      drag.position.y + dy * drag.scale,
    );
  }

  _onPointerEnd(ev, cancelled) {
    const drag = this._drag;
    if (drag?.pointerId !== ev.pointerId) return;
    this._drag = null;
    if (drag.moved && cancelled) {
      Object.assign(this._sensors[drag.index], drag.original);
    } else if (drag.moved) {
      // A click follows. Selecting the sensor would open its panel and shift the map, which
      // gets in the way of moving several sensors in a row.
      this._ignoreClick = true;
      this._emit();
    }
    this._requestRender();
  }

  _onKeyDown(index, ev) {
    this._ignoreClick = false;
    if (this._disabled) return;
    if (ev.key === 'Delete' || ev.key === 'Backspace') {
      ev.preventDefault();
      if (ev.repeat) return;
      this._selected = index;
      this._removeSelected();
      return;
    }
    const direction = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowUp: [0, -1],
      ArrowDown: [0, 1],
    }[ev.key];
    if (!direction) return;
    ev.preventDefault();
    const step = ev.shiftKey ? 10 : 1;
    const { x, y } = this._toView(this._sensors[index].x, this._sensors[index].y);
    this._moveSensor(index, x + direction[0] * step, y + direction[1] * step);
    this._emit();
  }

  // --- Rendering

  /** Render once after all the properties that change together are set. */
  _requestRender() {
    if (this._renderRequested) return;
    this._renderRequested = true;
    queueMicrotask(() => {
      this._renderRequested = false;
      if (this._hass && this._config) this._render();
    });
  }

  _reveal(element) {
    // Wait for the panel and the fields in it to render
    setTimeout(() => element.scrollIntoView({ block: 'nearest', behavior: 'smooth' }), 100);
  }

  _status(sensor) {
    const state = this._hass.states[sensor.entity];
    if (!state) return 'missing';
    return ['unavailable', 'unknown'].includes(state.state) ? 'unavailable' : 'ok';
  }

  _entityName(sensor) {
    return this._hass.states[sensor.entity]?.attributes.friendly_name ?? sensor.entity;
  }

  _render() {
    if (!this._bounds) {
      this._bounds = this._computeBounds();
      this._renderMap();
    }
    this._elements.add.disabled = this._disabled || this._adding;
    this._renderMarkers();
    this._renderAlert();
    this._renderPanels();
  }

  _renderMap() {
    const { map, svg } = this._elements;
    const { width, height } = this._viewSize();
    // Fill the dialog, unless that would make the map too tall to fit on the screen
    map.style.width = `min(100%, ${(60 * width) / height}vh)`;
    map.style.aspectRatio = `${width} / ${height}`;
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    svg.replaceChildren(
      ...this._config.walls.map((wall) => {
        const start = this._toView(wall.x1, wall.y1);
        const end = this._toView(wall.x2, wall.y2);
        const line = document.createElementNS(SVG_NS, 'line');
        line.setAttribute('x1', start.x);
        line.setAttribute('y1', start.y);
        line.setAttribute('x2', end.x);
        line.setAttribute('y2', end.y);
        return line;
      }),
    );
  }

  _createMarker(index) {
    const marker = document.createElement('button');
    marker.type = 'button';
    marker.innerHTML = '<span class="dot"></span><span class="name"></span>';
    marker.addEventListener('pointerdown', (ev) => this._onPointerDown(index, ev));
    marker.addEventListener('pointermove', (ev) => this._onPointerMove(ev));
    marker.addEventListener('pointerup', (ev) => this._onPointerEnd(ev, false));
    marker.addEventListener('pointercancel', (ev) => this._onPointerEnd(ev, true));
    marker.addEventListener('keydown', (ev) => this._onKeyDown(index, ev));
    return marker;
  }

  _renderMarkers() {
    while (this._markers.length > this._sensors.length) this._markers.pop().remove();
    while (this._markers.length < this._sensors.length) {
      const marker = this._createMarker(this._markers.length);
      this._markers.push(marker);
      this._elements.map.append(marker);
    }

    const { width, height } = this._viewSize();
    this._sensors.forEach((sensor, index) => {
      const marker = this._markers[index];
      const { x, y } = this._toView(sensor.x, sensor.y);
      const status = this._status(sensor);
      const name = sensor.label || this._entityName(sensor);
      const selected = index === this._selected;

      marker.style.left = `${(x / width) * 100}%`;
      marker.style.top = `${(y / height) * 100}%`;
      marker.className = `marker ${status}`;
      marker.classList.toggle('selected', selected);
      marker.classList.toggle('dragging', Boolean(this._drag?.moved) && this._drag.index === index);
      marker.disabled = Boolean(this._disabled);
      marker.title = sensor.entity;
      marker.setAttribute('aria-pressed', String(selected));
      marker.setAttribute(
        'aria-label',
        { ok: name, unavailable: `${name}, unavailable`, missing: `${name}, no longer exists` }[status],
      );
      marker.querySelector('.name').textContent = name;
    });
  }

  _renderAlert() {
    const { alert } = this._elements;
    const missing = this._sensors.filter((sensor) => this._status(sensor) === 'missing').length;
    alert.hidden = !missing;
    alert.textContent =
      missing === 1
        ? '1 sensor no longer exists. Select it on the map to replace or remove it.'
        : `${missing} sensors no longer exist. Select them on the map to replace or remove them.`;
  }

  /** Offer temperature sensors, including those that only have a unit and no device class. */
  _entitySelector(excluded) {
    const temperatures = Object.values(this._hass?.states ?? {}).filter(
      ({ entity_id: id, attributes }) =>
        id.startsWith('sensor.') &&
        (attributes.device_class === 'temperature' ||
          ['°C', '°F'].includes(attributes.unit_of_measurement)),
    );
    return {
      entity: {
        include_entities: temperatures.map((state) => state.entity_id),
        exclude_entities: excluded,
      },
    };
  }

  _renderPanels() {
    const { addPanel, addEntity, editPanel, editEntity, editLabel, status, remove } = this._elements;
    const placed = this._sensors.map((sensor) => sensor.entity);

    addPanel.hidden = !this._adding;
    if (this._adding) {
      addEntity.selector = this._entitySelector(placed);
      addEntity.value = '';
      addEntity.disabled = this._disabled;
    }

    const sensor = this._sensors[this._selected];
    editPanel.hidden = !sensor;
    if (sensor) {
      const sensorStatus = this._status(sensor);
      status.hidden = sensorStatus === 'ok';
      status.classList.toggle('missing', sensorStatus === 'missing');
      status.textContent =
        sensorStatus === 'missing'
          ? `${sensor.entity} no longer exists.`
          : `${sensor.entity} is unavailable at the moment.`;
      editEntity.selector = this._entitySelector(placed.filter((id) => id !== sensor.entity));
      editEntity.value = sensor.entity;
      editEntity.disabled = this._disabled;
      editLabel.value = sensor.label ?? '';
      editLabel.placeholder = this._entityName(sensor);
      editLabel.disabled = this._disabled;
      remove.disabled = this._disabled;
    }
  }
}

if (!customElements.get(ELEMENT_NAME)) {
  customElements.define(ELEMENT_NAME, SensorMapSelector);
}
