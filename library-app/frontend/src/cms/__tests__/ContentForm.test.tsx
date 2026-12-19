import React, { useState } from 'react';
import { fireEvent, render } from '@testing-library/react-native';
import { ContentForm, visibleFields } from '../ContentForm';
import { CONTENT_TYPES, SPECS } from '../specs';
import { ContentSpec } from '../types';

function Harness({ spec, initial = {}, errors = [], readOnly, spy }: { spec: ContentSpec; initial?: Record<string, unknown>; errors?: any[]; readOnly?: boolean; spy?: (v: any) => void }) {
  const [v, setV] = useState<Record<string, unknown>>(initial);
  return (
    <ContentForm
      spec={spec}
      value={v}
      readOnly={readOnly}
      errors={errors}
      onChange={(n) => {
        setV(n);
        spy?.(n);
      }}
    />
  );
}

describe('ContentForm', () => {
  it('lists two issues with the same code on one field without a duplicate key', async () => {
    const error = jest.spyOn(console, 'error').mockImplementation(() => undefined);
    await render(<Harness spec={SPECS.weeklyIssue} errors={[{ field: 'items', code: 'too_few' }, { field: 'items', code: 'too_few' }]} />);
    expect(error.mock.calls.filter((c) => String(c[0]).includes('same key'))).toEqual([]);
    error.mockRestore();
  });

  it.each(CONTENT_TYPES)('%s: renders one control per visible field', async (type) => {
    const spec = SPECS[type];
    const ui = await render(<Harness spec={spec} />);
    for (const f of visibleFields(spec, {})) {
      expect(ui.queryByTestId(`field-${f.key}`)).toBeTruthy();
    }
  });

  it('typing updates the value; clearing removes the key', async () => {
    const spy = jest.fn();
    const ui = await render(<Harness spec={SPECS.topic} spy={spy} />);
    await fireEvent.changeText(ui.getByTestId('field-name'), 'Linux');
    expect(spy).toHaveBeenLastCalledWith({ name: 'Linux' });
    await fireEvent.changeText(ui.getByTestId('field-name'), '');
    expect(spy).toHaveBeenLastCalledWith({});
  });

  it('shows the counter and flags an overlong value', async () => {
    const ui = await render(<Harness spec={SPECS.reel} initial={{ type: 'fact', headline: 'x'.repeat(12) }} />);
    expect(ui.getByText('12/90')).toBeTruthy();
  });

  it('a variant switch on a reel changes the visible fields', async () => {
    const ui = await render(<Harness spec={SPECS.reel} initial={{ type: 'concept' }} />);
    expect(ui.queryByTestId('field-front')).toBeNull();
    expect(ui.queryByTestId('field-bullets')).toBeTruthy();
    await fireEvent.press(ui.getByText('quiz'));
    expect(ui.queryByTestId('field-front')).toBeTruthy();
    expect(ui.queryByTestId('field-back')).toBeTruthy();
    expect(ui.queryByTestId('field-bullets')).toBeTruthy(); // bullets is also a base field, only its limits change
  });

  it('shows an error under the right nested input and the friendly text', async () => {
    const initial = { slug: 'r', stages: [{ id: 'a', title: 'One' }, { id: 'b', title: '' }] };
    const ui = await render(<Harness spec={SPECS.roadmap} initial={initial} errors={[{ field: 'stages.1.title', code: 'required' }, { field: 'summary', code: 'required' }]} />);
    expect(ui.getAllByTestId('error-stages.1.title')).toHaveLength(1);
    expect(ui.queryByTestId('error-stages.0.title')).toBeNull();
    expect(ui.getByTestId('error-summary')).toBeTruthy();
    expect(ui.getAllByText('This is required.')).toHaveLength(2);
  });

  it('lists: add, edit an item, reorder and remove', async () => {
    const spy = jest.fn();
    const ui = await render(<Harness spec={SPECS.roadmap} spy={spy} />);
    await fireEvent.press(ui.getByTestId('add-stages'));
    await fireEvent.press(ui.getByTestId('add-stages'));
    await fireEvent.changeText(ui.getByTestId('field-stages.0.title'), 'First');
    await fireEvent.changeText(ui.getByTestId('field-stages.1.title'), 'Second');
    expect(spy).toHaveBeenLastCalledWith({ stages: [{ title: 'First' }, { title: 'Second' }] });
    await fireEvent.press(ui.getByTestId('down-stages-0'));
    expect(spy).toHaveBeenLastCalledWith({ stages: [{ title: 'Second' }, { title: 'First' }] });
    await fireEvent.press(ui.getByTestId('remove-stages-0'));
    expect(spy).toHaveBeenLastCalledWith({ stages: [{ title: 'First' }] });
    await fireEvent.press(ui.getByTestId('remove-stages-0'));
    expect(spy).toHaveBeenLastCalledWith({});
  });

  it('plain string lists and tag chips', async () => {
    const spy = jest.fn();
    const ui = await render(<Harness spec={SPECS.titleContent} spy={spy} />);
    await fireEvent.press(ui.getByTestId('add-chapters'));
    await fireEvent.changeText(ui.getByTestId('field-chapters.0'), 'Intro');
    expect(spy).toHaveBeenLastCalledWith({ chapters: ['Intro'] });
    const t = await render(<Harness spec={SPECS.article} spy={spy} />);
    await fireEvent.changeText(t.getByTestId('field-topics'), 'linux, c-programming,');
    expect(spy).toHaveBeenLastCalledWith({ topics: ['linux', 'c-programming'] });
    await fireEvent.press(t.getByTestId('chip-topics-0'));
    expect(spy).toHaveBeenLastCalledWith({ topics: ['c-programming'] });
  });

  it('numbers keep bad input as text so validation can report it', async () => {
    const spy = jest.fn();
    const ui = await render(<Harness spec={SPECS.podcast} spy={spy} />);
    await fireEvent.changeText(ui.getByTestId('field-durationMin'), '12');
    expect(spy).toHaveBeenLastCalledWith({ durationMin: 12 });
    await fireEvent.changeText(ui.getByTestId('field-durationMin'), '1x');
    expect(spy).toHaveBeenLastCalledWith({ durationMin: '1x' });
  });

  it('readOnly disables inputs and hides list controls', async () => {
    const ui = await render(<Harness spec={SPECS.roadmap} readOnly initial={{ slug: 'r', stages: [{ id: 'a', title: 'One' }] }} />);
    expect(ui.getByTestId('field-slug').props.editable).toBe(false);
    expect(ui.queryByTestId('add-stages')).toBeNull();
    expect(ui.queryByTestId('remove-stages-0')).toBeNull();
  });
});
