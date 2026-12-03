// Mensaje del Panel sobre el aviso a Slack tras la decisión del asesor: debe explicar la causa real.
import test from 'node:test';
import assert from 'node:assert/strict';
import { slackDeliveryNote } from '../../frontend/js/validators.js';

test('aviso enviado a Slack se informa como éxito', () => {
  const note = slackDeliveryNote('sent', null);
  assert.equal(note.type, 'success');
  assert.match(note.text, /Aviso enviado a Slack/);
});

test('omitido por regla de negocio no muestra advertencia', () => {
  assert.deepEqual(slackDeliveryNote('skipped', null), { text: '', type: 'success' });
  assert.deepEqual(slackDeliveryNote(undefined, undefined), { text: '', type: 'success' });
});

test('canal no encontrado explica que hay que invitar al bot', () => {
  const note = slackDeliveryNote('failed', 'channel_not_found');
  assert.equal(note.type, 'warning');
  assert.match(note.text, /no encontró el canal/);
  assert.match(note.text, /\/invite/);
  assert.match(note.text, /no la repitas/);
  assert.doesNotMatch(note.text, /revisión de la integración/);
});

test('ambiente sin Slack es informativo, no advertencia', () => {
  const note = slackDeliveryNote('skipped', 'SLACK_NOT_CONFIGURED');
  assert.equal(note.type, 'info');
  assert.match(note.text, /no está configurado/);
});

test('errores de red o HTTP se describen como falta de respuesta de Slack', () => {
  for (const code of ['HTTP_500', 'ReadTimeout', 'ConnectError', 'RemoteProtocolError']) {
    const note = slackDeliveryNote('failed', code);
    assert.equal(note.type, 'warning');
    assert.match(note.text, /No hubo respuesta válida de Slack/, code);
  }
});

test('código desconocido de Slack se muestra tal cual', () => {
  const note = slackDeliveryNote('failed', 'fatal_error');
  assert.match(note.text, /Slack rechazó el aviso \(código fatal_error\)/);
  assert.match(slackDeliveryNote('failed', null).text, /Slack rechazó el aviso\./);
});
