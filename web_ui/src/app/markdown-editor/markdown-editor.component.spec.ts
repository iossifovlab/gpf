import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MarkdownEditorComponent } from './markdown-editor.component';
import { MarkdownModule, MarkdownService } from 'ngx-markdown';
import { UsersService } from 'app/users/users.service';
import { HttpClient, HttpHandler } from '@angular/common/http';
import { ConfigService } from 'app/config/config.service';
import { StoreModule } from '@ngrx/store';
import { APP_BASE_HREF } from '@angular/common';
import { UserInfo } from 'app/users/users';

class UsersServiceMock {
  public cachedUserInfo(): UserInfo {
    return {
      email: 'testmail@mail.com',
      isAdministrator: true,
      loggedIn: true,
    };
  }
}

describe('MarkdownEditorComponent', () => {
  let component: MarkdownEditorComponent;
  let fixture: ComponentFixture<MarkdownEditorComponent>;

  beforeEach(async() => {
    await TestBed.configureTestingModule({
      declarations: [MarkdownEditorComponent],
      providers: [
        MarkdownService,
        { provide: UsersService, useClass: UsersServiceMock },
        HttpClient,
        HttpHandler,
        ConfigService,
        { provide: APP_BASE_HREF, useValue: '' }
      ],
      imports: [MarkdownModule.forRoot(), StoreModule.forRoot({})]
    }).compileComponents();

    fixture = TestBed.createComponent(MarkdownEditorComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('should render the preview of markdown as an HTML string', () => {
    const html = component.editorOptions.parser('# Title\n\nSome *text*');
    expect(html).toBe('<h1>Title</h1>&#10;<p>Some <em>text</em></p>&#10;');
  });

  it('should sanitize the HTML of the preview', () => {
    const html = component.editorOptions.parser('<img src="x" onerror="alert(1)"><script>alert(2)</script>');
    expect(html).not.toContain('onerror');
    expect(html).not.toContain('<script');
  });

  it('should set markdown', () => {
    component.initialMarkdown = 'initial markdown text';
    component.markdown = 'current markdown';
    component.ngOnChanges();
    expect(component.markdown).toBe(component.initialMarkdown);
  });

  it('should close editor and change markdown to initial markdown', () => {
    component.initialMarkdown = 'initial markdown text';
    component.markdown = 'current markdown';
    component.editMode = true;
    component.close();
    expect(component.editMode).toBe(false);
    expect(component.markdown).toBe(component.initialMarkdown);
  });
});
