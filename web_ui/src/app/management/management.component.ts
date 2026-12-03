import { Component, OnInit, inject, ChangeDetectionStrategy } from '@angular/core';
import { Router } from '@angular/router';

import { UsersService } from '../users/users.service';
import { UserInfo } from 'app/users/users';

@Component({
  selector: 'gpf-management',
  templateUrl: './management.component.html',
  styleUrls: ['./management.component.css'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class ManagementComponent implements OnInit {
  private router = inject(Router);
  private usersService = inject(UsersService);

  public showTemplate = false;

  public ngOnInit(): void {
    const user: UserInfo = this.usersService.cachedUserInfo();
    this.checkUserInfo(user);
  }

  private checkUserInfo(user: UserInfo): void {
    if (user?.isAdministrator) {
      this.showTemplate = true;
    } else {
      this.router.navigate(['/']);
    }
  }
}
