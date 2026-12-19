/**
 * 通用控件 —— 对应 PyQt 侧的 widget/ 卡片组件。
 *
 * SpinCard / SwitchButtonCard / ComboBoxCard / PushButtonCard 在这里分别是
 * FieldRow + 一行 FieldControl；GroupCard 是 Card。标题与说明的排版
 * （标题 14px、说明 12px 灰字）沿用 qfluentwidgets 的 StrongBodyLabel +
 * CaptionLabel 组合。内部使用真实 Ant Design API。
 */

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Alert, Button, Input, InputNumber as AntInputNumber, Modal, Select, Switch as AntSwitch } from 'antd';
import { ArrowRight } from 'lucide-react';

import { useT } from './i18n';

/**
 * 卡片说明的极简富文本 —— 只支持 <b>（加粗）与换行。
 *
 * LocalizerZH 的说明里混着 `<br>` 和 `<font color=...><b>RPM</b></font>`
 * 这类 HTML（例如 `renpybox/module/Localizer/LocalizerZH.py:742-756`），
 * 原壳用 CaptionLabel 的富文本直接渲染。这里**不引入 HTML 渲染**（dangerouslySetInnerHTML
 * 用在文案上是没必要的风险面），只把换行和加粗两种真正影响版式的标记翻出来：
 * 换行决定卡高（1 行 66 / 2 行 82），加粗是原文就有的强调。颜色丢弃。
 */
function RichDescription(props: { text: string }) {
  const lines = String(props.text).split('\n');
  return (
    <>
      {lines.map((line, lineIndex) => (
        <span key={lineIndex} className="setting-card-description-line">
          {line.split(/(<b>.*?<\/b>)/g).map((piece, pieceIndex) => {
            const bold = /^<b>.*<\/b>$/.test(piece);
            const text = bold ? piece.slice(3, -4) : piece.replace(/<[^>]+>/g, '');
            if (!text) return null;
            return bold ? <b key={pieceIndex}>{text}</b> : <span key={pieceIndex}>{text}</span>;
          })}
        </span>
      ))}
    </>
  );
}

const TONE_TYPE = { info: 'info', success: 'success', warning: 'warning', error: 'error' } as const;

/** 设置行。单独出现时自带面板；放进 SettingsGroup 后只保留分隔线。 */
export function SettingCard(props: {
  title: ReactNode;
  description: ReactNode;
  children?: ReactNode;
}) {
  const { title, description, children } = props;
  return (
    <section className="rb-setting-row">
      <div className="rb-setting-text">
        <div className="rb-setting-title">{title}</div>
        <div className="rb-setting-desc">
          {typeof description === 'string' ? <RichDescription text={description} /> : description}
        </div>
      </div>
      {children ? <div className="rb-setting-control">{children}</div> : null}
    </section>
  );
}

export function PageHeader(props: {
  title: ReactNode;
  description?: ReactNode;
  titleExtra?: ReactNode;
  actions?: ReactNode;
}) {
  const { title, description, titleExtra, actions } = props;
  return (
    <header className="rb-page-header">
      <div>
        <div className="rb-page-title-row">
          <h1 className="rb-page-title">{title}</h1>
          {titleExtra}
        </div>
        {description ? <p className="rb-page-desc">{description}</p> : null}
      </div>
      {actions ? <div className="rb-page-actions">{actions}</div> : null}
    </header>
  );
}

export function SettingsGroup(props: {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  const { title, description, actions, children } = props;
  const headed = title != null || description != null || actions != null;
  return (
    <section className="rb-settings-group">
      {headed ? (
        <header className="rb-settings-head">
          <div className="rb-settings-head-copy">
            {title ? <h2 className="rb-settings-title">{title}</h2> : null}
            {description ? <p className="rb-settings-desc">{description}</p> : null}
          </div>
          {actions ? <div className="rb-settings-actions">{actions}</div> : null}
        </header>
      ) : null}
      {/* body 默认 16px；直接子级 Form 由 CSS 拉满宽度；含 SettingCard 行时去掉双份边距 */}
      <div className="rb-settings-body">{children}</div>
    </section>
  );
}

export function Switch(props: {
  checked: boolean;
  disabled?: boolean;
  onChange: (next: boolean) => void;
  label: string;
}) {
  const { checked, disabled, onChange, label } = props;
  return (
    <AntSwitch
      checked={checked}
      disabled={disabled}
      aria-label={label}
      onChange={(next) => onChange(next)}
    />
  );
}

/**
 * 数字输入：本地草稿 + 失焦/回车提交。
 *
 * 与 TextInput 同一个道理：InputNumber 的 onChange 每敲一个字符就触发，
 * 直接 onCommit 会触发异步落盘，外层把控件 disabled 掉（或把服务端值写回来），
 * 浏览器随即丢焦点，表现为「一次只能输入一个字、每打一个字都要再点一下」。
 * 这里只在本地更新草稿，真正提交留给 blur / 回车；聚焦期间不拿外部值覆盖草稿。
 */
export function NumberInput(props: {
  value: number;
  min: number;
  max: number;
  disabled?: boolean;
  label: string;
  onCommit: (next: number) => void;
}) {
  const { value, min, max, disabled, label, onCommit } = props;
  const [draft, setDraft] = useState<number | null>(Number.isFinite(value) ? value : null);
  const focused = useRef(false);
  // 用户是否真的改动过本次编辑。只点进去再离开不应该触发一次落盘。
  const focusedDirty = useRef(false);
  const draftRef = useRef<number | null>(draft);
  draftRef.current = draft;
  // onChange 必须同步写 draftRef：回车时 antd 先 flushInputValue 触发 onChange、
  // 再调 onPressEnter，只靠渲染时赋值会让 commit 读到上一个旧值。
  const updateDraft = (next: number | null) => {
    draftRef.current = next;
    setDraft(next);
  };
  useEffect(() => {
    // 正在输入时不要用外部值覆盖草稿，否则会把用户刚敲的数字顶回去。
    if (!focused.current) updateDraft(Number.isFinite(value) ? value : null);
  }, [value]);
  const commit = () => {
    const next = draftRef.current;
    const edited = focusedDirty.current;
    if (next === null || !Number.isFinite(next)) {
      // 清空后离开：回到上一个合法值，不把空值写进配置。
      updateDraft(Number.isFinite(value) ? value : null);
      return;
    }
    // 只做显示层的钳制，不因为「值越界」就自动提交：
    // 历史配置里可能存着越界值（例如下限 1 的字段存了 0），
    // 用户只是点进去再离开、一个字都没改，也触发一次落盘是很意外的。
    const clamped = Math.min(max, Math.max(min, next));
    if (clamped !== next) updateDraft(clamped);
    if (edited && clamped !== value) onCommit(clamped);
  };
  return (
    <AntInputNumber
      style={{ width: 120 }}
      aria-label={label}
      value={draft}
      min={min}
      max={max}
      disabled={disabled}
      onFocus={() => { focused.current = true; focusedDirty.current = false; }}
      onChange={(next) => {
        updateDraft(typeof next === 'number' && Number.isFinite(next) ? next : null);
        focusedDirty.current = true;
      }}
      onBlur={() => { focused.current = false; commit(); focusedDirty.current = false; }}
      onPressEnter={commit}
    />
  );
}

/**
 * 文本输入：本地草稿 + 失焦/回车提交。
 *
 * 不能每敲一个字符就 commit —— 提交会触发异步落盘并让外层把输入框
 * disabled，浏览器随即丢焦点，表现为「一次只能输入一个字」。
 * 外部值变化（例如切换页面后重新读设置）时用 useEffect 同步回草稿。
 */
export function TextInput(props: {
  value: string;
  label: string;
  disabled?: boolean;
  placeholder?: string;
  allowEmpty?: boolean;
  onCommit: (next: string) => void;
}) {
  const { value, label, disabled, placeholder, allowEmpty, onCommit } = props;
  const [draft, setDraft] = useState(value);
  const focused = useRef(false);
  useEffect(() => {
    // 正在输入时不要用外部值覆盖草稿，否则会把用户刚敲的字符顶掉。
    if (!focused.current) setDraft(value);
  }, [value]);
  const commit = () => {
    const next = draft;
    if (next === value) return;
    if (!allowEmpty && next === '') {
      setDraft(value);
      return;
    }
    onCommit(next);
  };
  return (
    <Input
      style={{ width: 240, maxWidth: '100%' }}
      aria-label={label}
      value={draft}
      disabled={disabled}
      placeholder={placeholder}
      onFocus={() => { focused.current = true; }}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={() => { focused.current = false; commit(); }}
      onPressEnter={commit}
    />
  );
}

export function SelectInput(props: {
  value: string;
  options: { value: string; label: string }[];
  label: string;
  disabled?: boolean;
  onCommit: (next: string) => void;
}) {
  const { value, options, label, disabled, onCommit } = props;
  return (
    <Select
      style={{ width: 200, maxWidth: '100%' }}
      popupMatchSelectWidth={false}
      aria-label={label}
      value={value}
      options={options}
      disabled={disabled}
      allowClear={false}
      onChange={(next) => {
        if (next != null) onCommit(String(next));
      }}
    />
  );
}

export function Banner(props: {
  tone?: 'info' | 'success' | 'warning' | 'error';
  children: ReactNode;
  onDismiss?: () => void;
}) {
  const { tone = 'info', children, onDismiss } = props;
  const t = useT();
  return (
    <Alert
      className="banner rb-banner-alert"
      type={TONE_TYPE[tone]}
      showIcon
      title={
        <div className="rb-banner">
          <div className="rb-banner-text">{children}</div>
          {onDismiss ? (
            <Button type="link" size="small" onClick={onDismiss}>{t('common_dismiss')}</Button>
          ) : null}
        </div>
      }
    />
  );
}

export function Dialog(props: {
  title: string;
  children?: ReactNode;
  confirmText?: string;
  cancelText?: string;
  extraText?: string;
  onConfirm?: () => void;
  onCancel: () => void;
  confirmDisabled?: boolean;
  extraDisabled?: boolean;
  /** 第三个按钮的独立回调；缺省时等同于取消（如「打开工作台」而不是「取消」）。 */
  onExtra?: () => void;
}) {
  const t = useT();
  const {
    title,
    children,
    confirmText = t('common_confirm'),
    cancelText = t('common_cancel'),
    extraText,
    onConfirm,
    onCancel,
    onExtra,
    confirmDisabled = false,
    extraDisabled = false,
  } = props;
  return (
    <Modal
      open
      centered
      onCancel={onCancel}
      width={560}
      title={title}
      closable={false}
      mask={{ closable: false }}
      keyboard
      className="dialog"
      footer={
        <div className="rb-dialog-actions">
          <Button onClick={onCancel}>{cancelText}</Button>
          {extraText ? <Button disabled={extraDisabled} onClick={onExtra ?? onCancel}>{extraText}</Button> : null}
          {onConfirm ? <Button type="primary" autoFocus disabled={confirmDisabled} onClick={onConfirm}>{confirmText}</Button> : null}
        </div>
      }
    >
      {children}
    </Modal>
  );
}

/** 推荐流程的下一步入口。未保存提示只做说明，离开确认仍由 App 的 dirty 守卫负责。 */
export function NextStepBar(props: { label: string; dirty: boolean; onNext: () => void }) {
  const { label, dirty, onNext } = props;
  const t = useT();
  return (
    <div className="rb-next-step" data-dirty={dirty || undefined}>
      <span className="rb-next-step-hint">{t(dirty ? 'flow_next_dirty' : 'flow_next_clean')}</span>
      <Button onClick={onNext} icon={<ArrowRight size={16} strokeWidth={1.75} />} iconPlacement="end">{label}</Button>
    </div>
  );
}

export function Empty(props: { children: ReactNode }) {
  return <div className="rb-empty">{props.children}</div>;
}
