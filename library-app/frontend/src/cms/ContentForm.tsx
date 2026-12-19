import React from 'react';
import { Text, View } from 'react-native';
import { ContentSpec, FieldSpec, Issue, ValidationCtx } from './types';
import { PathKey, getAt, pathKey, setAt } from './path';
import { issueMessage } from './messages';
import { FieldProps } from './fields/types';
import { BoolField, NumberField, SelectField, TextLikeField } from './fields/Primitive';
import { TagsField } from './fields/TagsField';
import { ListField } from './fields/ListField';

export interface ContentFormProps {
  spec: ContentSpec;
  value: Record<string, unknown>;
  onChange: (v: Record<string, unknown>) => void;
  errors?: Issue[];
  ctx?: ValidationCtx;
  readOnly?: boolean;
  /** Top-level fields shown but not editable (a club owner's own club id). */
  lockedKeys?: string[];
}

const RENDERERS: Record<FieldSpec['kind'], React.FC<FieldProps>> = {
  text: TextLikeField, longtext: TextLikeField, markdown: TextLikeField, url: TextLikeField, image: TextLikeField,
  audio: TextLikeField, date: TextLikeField, number: NumberField, bool: BoolField, select: SelectField,
  tags: TagsField, topicRefs: TagsField, titleRefs: TagsField, list: ListField
};

/** The fields shown for the current value: base fields, with the variant's fields replacing or extending them. */
export function visibleFields(spec: ContentSpec, value: Record<string, unknown>): FieldSpec[] {
  const variant = spec.variantKey ? (value[spec.variantKey] as string | undefined) : undefined;
  const extra = (variant && spec.variants?.[variant]) || [];
  const byKey = new Map(extra.map((f) => [f.key, f]));
  const merged = spec.fields.map((f) => byKey.get(f.key) ?? f);
  for (const f of extra) if (!spec.fields.some((b) => b.key === f.key)) merged.push(f);
  return merged.filter((f) => !f.showIf || value[f.showIf.key] === f.showIf.equals);
}

/** One generic form for every content type: pure props, no data fetching. */
export const ContentForm: React.FC<ContentFormProps> = ({ spec, value, onChange, errors = [], ctx, readOnly, lockedKeys = [] }) => {
  const make = (ro: boolean | undefined) => {
    const renderField = (f: FieldSpec, path: PathKey[], v: unknown, set: (v: unknown) => void): React.ReactNode => {
      const Comp = RENDERERS[f.kind];
      const key = pathKey(path);
      const mine = errors.filter((e) => e.field === key);
      return (
        <View>
          <Comp field={f} path={path} value={v} onChange={set} errors={errors} ctx={ctx} readOnly={ro} renderField={renderField} />
          {mine.map((e, n) => (
            <Text key={`${e.code}-${n}`} testID={`error-${key}`} className="text-xs text-red-600 mt-1">{issueMessage(e.code)}</Text>
          ))}
        </View>
      );
    };
    return renderField;
  };

  return (
    <View>
      {visibleFields(spec, value).map((f) => (
        <View key={f.key} className="mb-4">
          <Text className="text-xs font-bold text-slate-700 mb-1">{f.required ? `${f.label} *` : f.label}</Text>
          {f.help ? <Text className="text-[11px] text-slate-400 mb-1">{f.help}</Text> : null}
          {make(readOnly || lockedKeys.includes(f.key))(f, [f.key], getAt(value, [f.key]), (v) => onChange(setAt(value, [f.key], v)))}
        </View>
      ))}
    </View>
  );
};
