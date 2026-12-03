import {
  Component,
  EventEmitter,
  HostListener,
  Input,
  OnChanges,
  OnInit,
  Output,
  inject,
  ChangeDetectionStrategy,
  SecurityContext
} from '@angular/core';
import { DomSanitizer } from '@angular/platform-browser';
import { EditorOption } from 'angular-markdown-editor';
import { UsersService } from 'app/users/users.service';
import { marked } from 'marked';

@Component({
  selector: 'gpf-markdown-editor',
  templateUrl: './markdown-editor.component.html',
  styleUrls: ['./markdown-editor.component.css'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class MarkdownEditorComponent implements OnInit, OnChanges {
  private sanitizer = inject(DomSanitizer);
  private usersService = inject(UsersService);

  @Input() public initialMarkdown: string;
  @Input() public editable = true;

  @Output() public writeEvent = new EventEmitter<string>();

  public markdown: string;
  public editMode = false;
  public loading = true;
  public isUserAdmin = false;

  public editorOptions: EditorOption = {
    autofocus: true,
    iconlibrary: 'fa',
    width: 1105,
    resize: 'both',
    fullscreen: {enable: false, icons: undefined},
    // The editor needs the preview HTML synchronously. The parse of
    // ngx-markdown 22 is async, so the parser runs marked and the sanitizer
    // of ngx-markdown's default options itself.
    parser: (val: string): string => {
      const html = marked.parse(val.trim(), { async: false });
      return this.sanitizer.sanitize(SecurityContext.HTML, html) ?? '';
    }
  };

  @HostListener('keydown', ['$event']) public onKeyDown($event: KeyboardEvent): void {
    if ($event.ctrlKey && $event.code === 'Enter') {
      this.save();
    }
  }

  public ngOnInit(): void {
    this.isUserAdmin = this.usersService.cachedUserInfo().isAdministrator;
  }

  public ngOnChanges(): void {
    this.markdown = this.initialMarkdown;
  }

  public close(): void {
    this.editMode = false;
    if (this.markdown !== this.initialMarkdown) {
      this.markdown = this.initialMarkdown;
    }
  }

  public togglePreview(): void {
    const previewButton = document.querySelector('[title="Preview"]');
    if (this.markdown.length !== 0) {
      previewButton.removeAttribute('disabled');
    } else {
      previewButton.setAttribute('disabled', '');
    }
  }

  public disablePreviewOnLoad(toDisable: boolean): void {
    if (toDisable) {
      const previewButton = document.querySelector('[title="Preview"]');
      previewButton.setAttribute('disabled', '');
    }
  }

  public save(): void {
    this.loading = true;
    this.editMode = false;
    if (this.markdown !== this.initialMarkdown) {
      this.writeEvent.emit(this.markdown);
      this.initialMarkdown = this.markdown;
    }
  }
}
