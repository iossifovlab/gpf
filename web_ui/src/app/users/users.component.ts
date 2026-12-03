import { Component, OnInit, inject, ChangeDetectionStrategy } from '@angular/core';
import { UsersService } from './users.service';
import { ConfigService } from '../config/config.service';
import { AuthService } from 'app/auth.service';
import { Router } from '@angular/router';
import { APP_BASE_HREF } from '@angular/common';
import { UserInfo } from './users';

@Component({
  selector: 'gpf-users',
  templateUrl: './users.component.html',
  styleUrls: ['./users.component.css'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class UsersComponent implements OnInit {
  private usersService = inject(UsersService);
  private config = inject(ConfigService);
  private authService = inject(AuthService);
  private router = inject(Router);
  private baseHref = inject(APP_BASE_HREF);

  public userInfo: UserInfo = null;

  public ngOnInit(): void {
    this.userInfo = this.usersService.cachedUserInfo();
  }

  public navigateTo(url: string): void {
    window.location.href = url;
  };

  public login(): void {
    this.navigateTo(this.buildAuthUrl());
  }

  private buildAuthUrl(): string {
    const codeChallenge = this.authService.generatePKCE();
    const state = {
      came_from: this.router.url
    };
    return `${this.config.rootUrl}${this.baseHref}`
      + 'o/authorize/?response_type=code'
      + '&code_challenge_method=S256'
      + `&code_challenge=${codeChallenge}`
      + '&scope=read'
      + `&client_id=${this.config.oauthClientId}`
      + `&redirect_uri=${window.location.origin}${this.baseHref}login`
      + `&state=${btoa(JSON.stringify(state))}`;
  }

  public logout(): void {
    // Disable the logout button to prevent clicking it multiple times, as well as to add an immediate visual response
    (document.getElementById('log-out-button') as HTMLButtonElement).disabled = true;
    this.usersService.logout().subscribe(() => {});
  }
}
